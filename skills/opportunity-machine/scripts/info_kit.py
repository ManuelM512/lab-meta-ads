#!/usr/bin/env python3
"""Pagina de venta, kit de anuncios y regla de publicabilidad (M5-P3).

API publica:
    build_sales_page(conn, offer_id, info_cfg, out_dir) -> int            # id del asset kind='sales_page'
    tracking_url(checkout_url, asset_code, info_cfg) -> str
    build_kit(conn, offer_id, info_cfg, data_dir, reports_dir, allow_simulated=False) -> dict
        # {"publishable", "blockers", "dir", "report"}

Un kit es publicable solo si: hay URL de cobro real, todas las promesas y piezas vigentes tienen aprobacion de una
persona atada al contenido actual, hay al menos 1 texto y 1 imagen aprobados, la pagina esta aprobada, el linter no
bloquea nada y la garantia cubre el plazo legal. Una aprobacion simulada (simulated=1) nunca cuenta, salvo
``allow_simulated=True`` (solo para ensayos).

CLI: --db P --offer OFFER_ID [--data-dir D] [--reports-dir R] [--allow-simulated]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import approvals  # noqa: E402
import compliance_lint  # noqa: E402
from common import Raw, esc, kpi_band, note_box, now_iso, render_page, table, write_report  # noqa: E402
from info_config import load_info_config, meta, val  # noqa: E402

PAGE_KIND = "sales_page"
UNLOCALIZED_MARK = "sin localizar"  # lo deja transfer cuando falta el tema del destino
_SKIP_STATES = ("rechazado",)

_L = {
    "es": {
        "includes": "Qué incluye", "for_h": "Para quién es y para quién no", "for_yes": "Es para", "for_no": "No es para",
        "guar_h": "Garantía", "faq_h": "Preguntas frecuentes", "price": "Precio", "cta": "Quiero el material",
        "guar_line": "Reembolso completo dentro de {d} días.", "no_guar": "Descarga inmediata.",
        "for_default": "Quien quiere pasos claros y plantillas listas para usar, a su ritmo.",
        "notfor_default": "Quien no tiene tiempo para aplicar los pasos.",
        "faq": [("¿Cómo recibo el material?", "Después del pago, la plataforma te da acceso a la descarga."),
                ("¿Qué pasa si no me sirve?", "{guar}"),
                ("¿Es un pago único?", "Sí: {price}, sin cargos recurrentes."),
                ("¿Necesito conocimientos previos?", "No. Cada paso está explicado con ejemplos.")],
        "legal_h": "Información legal", "withdraw": "Plazo de arrepentimiento en {country}: {d} días desde la compra.",
        "withdraw_btn": "Botón de arrepentimiento", "withdraw_note": "Para ejercer el arrepentimiento escribe a {mail} o usa el soporte de {platform}.",
        "withdraw_note_voseo": "Para ejercer el arrepentimiento escribí a {mail} o usá el soporte de {platform}.",
        "support": "Soporte: {mail}", "support_plat": "Soporte: a través de {platform}.", "image_alt": "Portada de {name}",
    },
    "en": {
        "includes": "What is included", "for_h": "Who it is for and who it is not", "for_yes": "It is for", "for_no": "It is not for",
        "guar_h": "Guarantee", "faq_h": "Frequently asked questions", "price": "Price", "cta": "Get the material",
        "guar_line": "Full refund within {d} days.", "no_guar": "Instant download.",
        "for_default": "Anyone who wants clear steps and ready-to-use templates, at their own pace.",
        "notfor_default": "Anyone who has no time to apply the steps.",
        "faq": [("How do I get the material?", "After payment, the platform gives you access to the download."),
                ("What if it does not work for me?", "{guar}"),
                ("Is it a one-time payment?", "Yes: {price}, no recurring charges."),
                ("Do I need prior knowledge?", "No. Every step is explained with examples.")],
        "legal_h": "Legal information", "withdraw": "Withdrawal period in {country}: {d} days from purchase.",
        "withdraw_btn": "Withdrawal button", "withdraw_note": "To withdraw, write to {mail} or use {platform} support.",
        "support": "Support: {mail}", "support_plat": "Support: through {platform}.", "image_alt": "Cover of {name}",
    },
}


# --------------------------------------------------------------------------- utilidades

def _j(raw: Any, default: Any) -> Any:
    if raw in (None, ""):
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _row(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict | None:
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r is not None else None


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _clean(text: Any) -> str:
    import info_offer
    return info_offer._clean(text)


def _money(amount: Any, currency: Any) -> str:
    """Un monto con dos decimales y su moneda; nunca mezcla monedas."""
    try:
        return f"{float(amount):.2f} {str(currency or '').strip()}".strip()
    except (TypeError, ValueError):
        return ""


def _snap(asset: dict) -> dict:
    """Mismo snapshot que usa info_offer para las piezas: lo que se aprueba es el contenido actual."""
    return {"asset_code": asset["asset_code"], "text_json": _j(asset.get("text_json"), {}), "sha256": asset.get("sha256")}


def _state(conn: sqlite3.Connection, stype: str, sid: int, gate: str, snapshot: Any) -> str:
    """aprobado | simulado | rechazado | pendiente (sin pedido, caducado o contenido cambiado)."""
    r = _row(conn, "SELECT status, COALESCE(simulated,0) sim FROM approvals WHERE subject_type=? AND subject_id=? AND gate=? "
                   "AND snapshot_sha256=?", (stype, sid, gate, approvals.content_hash(snapshot)))
    if r is None:
        return "pendiente"
    if r["status"] == "aprobado":
        return "simulado" if r["sim"] else "aprobado"
    return "rechazado" if r["status"] == "rechazado" else "pendiente"


def _lang(offer_json: dict, product: dict) -> str:
    lang = str(product.get("language") or str(offer_json.get("locale") or "es").split("-")[0]).lower()
    return lang if lang in _L else "es"


_EMAIL_RE = re.compile(r"^[^@\s<>\"']+@([^@\s<>\"']+\.[A-Za-z]{2,})$")


def _support_email_problem(info_cfg: dict) -> str:
    """'' si el correo de soporte sirve; si no, el motivo (vacío, mal formado o de un dominio de ejemplo)."""
    mail = str(val(info_cfg, "create.support_email", "") or "").strip()
    if not mail:
        return "vacío"
    m = _EMAIL_RE.match(mail)
    if not m:
        return f"mal formado ({mail[:40]})"
    domain = m.group(1).lower()
    for d in val(info_cfg, "offer.placeholder_email_domains", ["example.com", "example.org", "example.net"]) or []:
        d = str(d).lower().strip()
        if d and (domain == d or domain.endswith("." + d)):
            return f"de ejemplo ({domain})"
    return ""


def _country(offer_json: dict) -> str:
    return str(offer_json.get("country") or "").upper()


# --------------------------------------------------------------------------- seguimiento

def tracking_url(checkout_url: str, asset_code: str, info_cfg: dict, offer_id: int | None = None) -> str:
    """Agrega utm_source=meta, utm_campaign=o<offer_id> (si se da ``offer_id``), utm_content=<asset_code> y, en Hotmart,
    el parametro de seguimiento ``sales.hotmart.tracking_param`` (C, por verificar). Conserva los parametros previos."""
    url = str(checkout_url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    q = list(parse_qsl(parts.query, keep_blank_values=True))
    add: list[tuple[str, str]] = [("utm_source", "meta")]
    if offer_id not in (None, ""):
        add.append(("utm_campaign", f"o{offer_id}"))
    add.append(("utm_content", str(asset_code)))
    host = (parts.hostname or "").lower()
    if host == "hotmart.com" or host.endswith(".hotmart.com"):
        param = str(val(info_cfg, "sales.hotmart.tracking_param", "sck") or "").strip()
        if param:
            add.append((param, str(asset_code)))
    keys = {k for k, _ in add}
    q = [(k, v) for k, v in q if k not in keys] + add
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))


def _track(checkout: str, code: str, offer_id: int, info_cfg: dict) -> str:
    return tracking_url(checkout, code, info_cfg, offer_id)


# --------------------------------------------------------------------------- pagina de venta

def _page_texts(conn: sqlite3.Connection, offer: dict, product: dict, info_cfg: dict) -> dict:
    oj = _j(offer.get("offer_json"), {})
    lang = _lang(oj, product)
    t = _L[lang]
    claims = _rows(conn, "SELECT kind, text FROM info_claims WHERE offer_id=? ORDER BY id", (offer["id"],))
    promesas = [c["text"] for c in claims if c["kind"] == "promesa"]
    name = _clean(product.get("name") or oj.get("product_name") or "")
    days = int(offer.get("guarantee_days") or 0)
    guar_claim = next((c["text"] for c in claims if c["kind"] == "garantia"), "")
    guar = guar_claim or (t["guar_line"].format(d=days) if days > 0 else t["no_guar"])
    price = _money(offer.get("price"), offer.get("currency"))
    vrow = _row(conn, "SELECT outline_json FROM info_product_versions WHERE id=?", (offer.get("version_id"),)) or {}
    outline = _j(vrow.get("outline_json"), {})
    outline = outline if isinstance(outline, dict) else {}
    audience = _clean(outline.get("audience") or outline.get("for") or "") or t["for_default"]
    not_for = _clean(outline.get("not_for") or "") or t["notfor_default"]
    # el titular de la pagina es el nombre del producto (no lleva el limite del titular de un anuncio); el subtitulo es la
    # primera promesa que no es un titular de anuncio (la que sale de la primera oracion del texto principal)
    hmax = int(val(info_cfg, "offer.ad_headline_max", 27))
    subtitle = next((p for p in promesas if len(p) > hmax), "")
    return {
        "lang": lang, "name": name, "headline": name or (promesas[0] if promesas else ""),
        "subtitle": subtitle,
        "includes": [_clean(x) for x in (oj.get("includes") or []) if _clean(x)],
        "for": audience, "not_for": not_for, "guarantee_days": days, "guarantee": guar, "price": price,
        "cta": t["cta"], "faq": [[q, a.format(guar=guar, price=price)] for q, a in t["faq"]],
        "checkout_url": str(offer.get("checkout_url") or "").strip(),
        "legal_days": oj.get("legal_days"), "country": _country(oj), "platform": str(offer.get("platform") or ""),
        "uy_button": bool(val(info_cfg, "offer.uy_withdrawal_button", True)) and _country(oj) == "UY",
        # el correo no se guarda en la base (text_json): se lee de la configuracion al dibujar y solo su hash ata la aprobacion
        "support_sha": approvals.content_hash(str(val(info_cfg, "create.support_email", "") or "").strip()),
    }


def _lint_blocks(texts: list[str]) -> list[dict]:
    out = []
    for tx in texts:
        if not str(tx or "").strip():
            continue
        res = compliance_lint.lint_text(tx, proof_strict=True, urgency_basis=False)
        out += [{"rule_id": v.get("rule_id"), "text": tx[:80]} for v in res["violations"] if v.get("severity") == "block"]
    return out


def _flat_texts(tx: dict) -> list[str]:
    flat = [tx["headline"], tx["subtitle"], tx["for"], tx["not_for"], tx["guarantee"]] + list(tx["includes"])
    for q, a in tx["faq"]:
        flat += [q, a]
    return flat


def _render_page(tx: dict, code: str, offer_id: int, info_cfg: dict, image_rel: str | None) -> str:
    t = _L[tx["lang"]]
    href = _track(tx["checkout_url"], code, offer_id, info_cfg) or "#"

    def cta() -> str:
        return f'<p><a class="cta" href="{esc(href)}" rel="noopener">{esc(tx["cta"])} - {esc(tx["price"])}</a></p>'

    inc = "".join(f"<li>{esc(i)}</li>" for i in tx["includes"]) or ""
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in tx["faq"])
    img = f'<img src="{esc(image_rel)}" alt="{esc(t["image_alt"].format(name=tx["name"]))}" />' if image_rel else ""
    legal = []
    if tx["legal_days"] not in (None, ""):
        legal.append(f'<p>{esc(t["withdraw"].format(country=tx["country"], d=tx["legal_days"]))}</p>')
    mail = str(val(info_cfg, "create.support_email", "") or "").strip()
    if tx["uy_button"]:
        voseo = tx["lang"] == "es" and bool(val(info_cfg, f"transfer.target_markets.{tx['country']}.voseo", False)) if tx["country"] else False
        note = t["withdraw_note_voseo" if voseo else "withdraw_note"].format(mail=mail or tx["platform"], platform=tx["platform"])
        legal.append(f'<p><a id="boton-arrepentimiento" href="#boton-arrepentimiento">{esc(t["withdraw_btn"])}</a></p>'
                     f'<p class="small">{esc(note)}</p>')
    legal.append(f'<p>{esc(t["support"].format(mail=mail) if mail else t["support_plat"].format(platform=tx["platform"]))}</p>')
    css = ("body{margin:0;background:#FFFBF5;color:#1A1816;font:18px/1.55 Georgia,'Times New Roman',serif}"
           "main{max-width:720px;margin:0 auto;padding:32px 20px 64px}h1{font-size:2rem;line-height:1.2;margin:.2em 0}"
           "h2{border-top:3px solid #1A1816;padding-top:.5em;font-size:1.2rem}.sub{color:#444}img{max-width:100%;height:auto;border-radius:2px}"
           ".cta{display:inline-block;background:#990F3D;color:#fff;padding:12px 22px;border-radius:2px;text-decoration:none;font-weight:bold}"
           "footer{border-top:3px solid #1A1816;margin-top:40px;font-size:.85rem;color:#444}.small{font-size:.8rem}"
           "details{border-bottom:1px solid #ddd;padding:6px 0}")
    return (f'<!DOCTYPE html>\n<html lang="{esc(tx["lang"])}"><head><meta charset="UTF-8" />'
            f'<meta name="viewport" content="width=device-width, initial-scale=1" /><title>{esc(tx["headline"])}</title>'
            f"<style>{css}</style></head><body><main>"
            f'<h1>{esc(tx["headline"])}</h1>' + (f'<p class="sub">{esc(tx["subtitle"])}</p>' if tx["subtitle"] else "") +
            f"{img}{cta()}<h2>{esc(t['includes'])}</h2><ul>{inc}</ul>"
            f"<h2>{esc(t['for_h'])}</h2><p><strong>{esc(t['for_yes'])}:</strong> {esc(tx['for'])}</p>"
            f"<p><strong>{esc(t['for_no'])}:</strong> {esc(tx['not_for'])}</p>"
            f"<h2>{esc(t['guar_h'])}</h2><p>{esc(tx['guarantee'])}</p><h2>{esc(t['faq_h'])}</h2>{faq}{cta()}"
            f"<footer><h2>{esc(t['legal_h'])}</h2>{''.join(legal)}</footer></main></body></html>\n")


def build_sales_page(conn: sqlite3.Connection, offer_id: int, info_cfg: dict, out_dir: Path) -> int:
    """Genera ``out_dir/index.html`` y su asset kind='sales_page' (uno por oferta) con su propio gate aprobar_pieza.

    Devuelve el id del asset. Si el contenido cambia, el hash cambia y la aprobacion previa deja de valer."""
    offer = _row(conn, "SELECT * FROM info_offers WHERE id=?", (offer_id,))
    if offer is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    product = _row(conn, "SELECT * FROM info_products WHERE id=?", (offer["product_id"],)) or {}
    tx = _page_texts(conn, offer, product, info_cfg)
    text_json = json.dumps(tx, ensure_ascii=False, sort_keys=True)
    sha = approvals.content_hash(tx)
    blocks = _lint_blocks(_flat_texts(tx))
    lint = json.dumps({"ok": not blocks, "rules": [b["rule_id"] for b in blocks], "blocks": blocks}, ensure_ascii=False)
    row = _row(conn, "SELECT * FROM info_assets WHERE offer_id=? AND kind=? ORDER BY id LIMIT 1", (offer_id, PAGE_KIND))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    status = "bloqueada_lint" if blocks else (row["status"] if row and row["sha256"] == sha and row["status"] != "bloqueada_lint"
                                              else "borrador")
    if row is None:
        cur = conn.execute("INSERT INTO info_assets(offer_id, kind, variant, sha256, text_json, lint_json, status, created_at) "
                           "VALUES(?,?,?,?,?,?,?,?)", (offer_id, PAGE_KIND, "pagina", sha, text_json, lint, status, now_iso()))
        aid = int(cur.lastrowid)
        conn.execute("UPDATE info_assets SET asset_code=? WHERE id=?", (f"A{aid}", aid))
    else:
        aid = int(row["id"])
        conn.execute("UPDATE info_assets SET sha256=?, text_json=?, lint_json=?, status=? WHERE id=?",
                     (sha, text_json, lint, status, aid))
    conn.commit()
    asset = _row(conn, "SELECT * FROM info_assets WHERE id=?", (aid,))
    img = next((a for a in _rows(conn, "SELECT * FROM info_assets WHERE offer_id=? AND kind='ad_image' ORDER BY id", (offer_id,))
                if a.get("path") and Path(str(a["path"])).is_file()), None)
    image_rel = None
    if img:
        image_rel = "cover" + Path(str(img["path"])).suffix
        shutil.copyfile(str(img["path"]), out_dir / image_rel)
    html = _render_page(tx, asset["asset_code"], offer_id, info_cfg, image_rel)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    conn.execute("UPDATE info_assets SET path=? WHERE id=?", (str(out_dir / "index.html"), aid))
    conn.commit()
    if not blocks:
        approvals.request(conn, offer.get("niche_slug") or "", "asset", aid, "aprobar_pieza", _snap(asset))
    return aid


# --------------------------------------------------------------------------- publicabilidad

def _evaluate(conn: sqlite3.Connection, offer: dict, info_cfg: dict, page_id: int | None, allow_simulated: bool) -> dict:
    import offer_forge
    blockers: list[str] = []
    warnings: list[str] = []
    oj = _j(offer.get("offer_json"), {})
    simulated = 0

    def judge(state: str) -> bool:
        nonlocal simulated
        if state == "aprobado":
            return True
        if state == "simulado":
            simulated += 1
            return allow_simulated
        return False

    # nombre y promesa localizados
    prod = _row(conn, "SELECT name FROM info_products WHERE id=?", (offer.get("product_id"),)) or {}
    claim_texts = [r["text"] for r in _rows(conn, "SELECT text FROM info_claims WHERE offer_id=?", (offer["id"],))]
    if any(UNLOCALIZED_MARK in str(t or "").lower() for t in [prod.get("name"), oj.get("product_name"), *claim_texts]):
        blockers.append("el nombre o la promesa del producto tienen un marcador \"sin localizar\": falta el tema en el "
                        "idioma del destino (pasar --target-industry o --dest-queries y rehacer el traslado)")

    # correo de soporte: la pagina y el LEEME lo publican
    mail_problem = _support_email_problem(info_cfg)
    if mail_problem:
        blockers.append(f"correo de soporte {mail_problem}: cargá uno real en create.support_email")

    # cobro
    if offer_forge.is_placeholder_url(offer.get("checkout_url")):
        blockers.append("URL de cobro ausente o de ejemplo: cargá la real con info_offer --set-checkout")

    # promesas
    claims = _rows(conn, "SELECT * FROM info_claims WHERE offer_id=? ORDER BY id", (offer["id"],))
    if not claims:
        blockers.append("la oferta no tiene promesas registradas")
    pend_claims = []
    for c in claims:
        st = _state(conn, "claim", c["id"], "aprobar_promesa", {"text": c["text"], "kind": c["kind"], "offer_id": offer["id"]})
        if st == "rechazado":
            blockers.append(f"promesa rechazada: {c['text'][:60]}")
        elif not judge(st):
            pend_claims.append(c["id"])
    if pend_claims:
        blockers.append(f"{len(pend_claims)} promesa(s) sin aprobación vigente")

    # piezas
    assets = _rows(conn, "SELECT * FROM info_assets WHERE offer_id=? ORDER BY id", (offer["id"],))
    pieces: list[dict] = []
    ok_copies = ok_images = 0
    lint_blocks: list[str] = []
    page_ok = False
    for a in assets:
        if not a.get("asset_code"):
            a["asset_code"] = f"A{a['id']}"
            conn.execute("UPDATE info_assets SET asset_code=? WHERE id=?", (a["asset_code"], a["id"]))
            conn.commit()
        if a["status"] == "bloqueada_lint":
            blockers.append(f"{a['asset_code']} ({a['kind']}) bloqueada por el linter")
            pieces.append(dict(a, approval="bloqueada_lint"))
            continue
        if a["status"] == "pendiente_render":
            blockers.append(f"{a['asset_code']} ({a['kind']}) sin render")
            pieces.append(dict(a, approval="pendiente_render"))
            continue
        st = _state(conn, "asset", a["id"], "aprobar_pieza", _snap(a))
        pieces.append(dict(a, approval=st))
        if st == "rechazado" or a["status"] in _SKIP_STATES:
            continue
        good = judge(st)
        if not good:
            blockers.append(f"{a['asset_code']} ({a['kind']}) sin aprobación vigente")
            continue
        if a["kind"] == "ad_copy":
            ok_copies += 1
            for field in ("primary", "headline", "description"):
                res = compliance_lint.lint_text(_j(a["text_json"], {}).get(field, ""), proof_strict=True, urgency_basis=False)
                lint_blocks += [f"{a['asset_code']}.{field}: {v['rule_id']}" for v in res["violations"] if v.get("severity") == "block"]
        elif a["kind"] == "ad_image":
            if a.get("path") and Path(str(a["path"])).is_file():
                ok_images += 1
            else:
                blockers.append(f"{a['asset_code']} (ad_image) aprobada pero sin archivo")
        elif a["kind"] == PAGE_KIND:
            page_ok = True
            lint_blocks += [f"{a['asset_code']}: {r}" for r in _j(a.get("lint_json"), {}).get("rules", [])]
    if ok_copies < 1:
        blockers.append("falta al menos 1 texto de anuncio aprobado")
    if ok_images < 1:
        blockers.append("falta al menos 1 imagen de anuncio aprobada")
    if not page_ok:
        blockers.append("la página de venta no está aprobada")
    for cl in claims:
        res = compliance_lint.lint_text(cl["text"], proof_strict=True, urgency_basis=False)
        lint_blocks += [f"promesa {cl['id']}: {v['rule_id']}" for v in res["violations"] if v.get("severity") == "block"]
    if lint_blocks:
        blockers.append("el linter bloquea: " + "; ".join(lint_blocks[:6]))

    # garantia
    legal = oj.get("legal_days")
    days = int(offer.get("guarantee_days") or 0)
    if legal in (None, ""):
        warnings.append(f"plazo legal sin dato para {oj.get('country') or 'el país'}: se cumple solo la garantía por defecto")
    else:
        if days < int(legal):
            blockers.append(f"la garantía ({days} días) es menor al plazo legal ({legal} días)")
        # la pagina publica el plazo legal como hecho: la hoja que lo guarda tiene que estar confirmada
        conf = (meta(info_cfg, "offer.legal_withdrawal_days") or {}).get("confidence")
        ok_conf = [str(c) for c in (val(info_cfg, "offer.legal_confirmed_confidences", ["dueño", "A"]) or [])]
        if conf not in ok_conf:
            blockers.append(f"el plazo legal de arrepentimiento ({legal} días en {oj.get('country') or 'el país'}) se publica como "
                            f"hecho pero la hoja offer.legal_withdrawal_days tiene confianza {conf or 'desconocida'}: confirmala "
                            f"(confianza {' o '.join(ok_conf)}) en infoproduct.config.json antes de publicar")
    min_days = int(val(info_cfg, "offer.guarantee_days_default", 0) or 0)
    if days < min_days:
        blockers.append(f"la garantía ({days} días) es menor al mínimo configurado ({min_days} días)")

    if simulated and not allow_simulated:
        blockers.append(f"no publicable: aprobaciones simuladas ({simulated}); lo simulado nunca vuelve publicable un kit real")
    elif simulated:
        warnings.append(f"se aceptaron {simulated} aprobación(es) simulada(s) por allow_simulated")
    return {"blockers": blockers, "warnings": warnings, "pieces": pieces, "simulated": simulated, "legal": legal}


def _plan_state(conn: sqlite3.Connection, offer_id: int) -> str:
    try:
        import info_test_plan
        exp = _row(conn, "SELECT * FROM experiments WHERE info_offer_id=? ORDER BY id DESC LIMIT 1", (offer_id,))
        if exp is None:
            return "sin plan de test"
        ok = approvals.is_approved(conn, "experiment", int(exp["id"]), "aprobar_plan_test", info_test_plan.plan_snapshot(exp),
                                   allow_simulated=False)
        return "aprobado" if ok else "pendiente de aprobación"
    except Exception as exc:  # noqa: BLE001 - declarado en la guia
        return f"sin verificar ({type(exc).__name__})"


def _guide_html(offer: dict, product_name: str, cands: list[dict], plan_state: str, publishable: bool, steps_cfg: tuple[int, int]) -> str:
    lo, hi = steps_cfg
    rows = [(a["asset_code"], a["kind"], a["variant"] or "", a["approval"],
             f"{product_name} [{a['asset_code']}]" if a["kind"] != PAGE_KIND else "(no es un anuncio)") for a in cands]
    steps = Raw(
        "<ol>"
        "<li>Objetivo de campaña: <strong>Ventas</strong>; evento de conversión: <strong>Compra</strong>.</li>"
        f"<li>Nombre de cada anuncio: <code>{esc(product_name)} [A&lt;n&gt;]</code>. Es obligatorio: la auditoría lee el código del nombre.</li>"
        f"<li>De {lo} a {hi} anuncios por conjunto, con público amplio.</li>"
        "<li>Usá solo las piezas con estado <strong>aprobado</strong>; las demás no se suben.</li>"
        "<li>No lances nada antes de que el plan de test tenga aprobada la puerta <code>aprobar_plan_test</code>.</li></ol>")
    secs = [
        {"num": "01", "title": "Estado del kit", "html": note_box(
            "Kit publicable: las promesas y piezas están aprobadas." if publishable else
            "No publicable todavía: revisá los bloqueos en el reporte del kit antes de subir nada.", "teal" if publishable else "warn") +
            kpi_band([{"label": "Plan de test", "value": plan_state}])},
        {"num": "02", "title": "Pasos de subida", "html": steps},
        {"num": "03", "title": "Piezas y códigos", "html": table(["Código", "Tipo", "Variante", "Aprobación", "Nombre del anuncio"], rows)},
    ]
    return render_page(f"Guía de subida - {product_name}", "KIT DE ANUNCIOS", "Cómo cargar los anuncios a mano en Meta Ads.", secs)


def build_kit(conn: sqlite3.Connection, offer_id: int, info_cfg: dict, data_dir: Path, reports_dir: Path,
              allow_simulated: bool = False) -> dict:
    """Arma ``data_dir/info-kit/<offer_id>/`` y ``reportes/kit-info-<offer_id>.html``; devuelve la regla de publicabilidad."""
    offer = _row(conn, "SELECT * FROM info_offers WHERE id=?", (offer_id,))
    if offer is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    product = _row(conn, "SELECT * FROM info_products WHERE id=?", (offer["product_id"],)) or {}
    kit_dir = Path(data_dir) / "info-kit" / str(offer_id)
    (kit_dir / "ads").mkdir(parents=True, exist_ok=True)
    page_id, page_err = None, ""
    try:
        page_id = build_sales_page(conn, offer_id, info_cfg, kit_dir / "page")
    except Exception as exc:  # noqa: BLE001 - se declara como bloqueo
        page_err = f"{type(exc).__name__}: {exc}"[:200]
    offer = _row(conn, "SELECT * FROM info_offers WHERE id=?", (offer_id,))
    ev = _evaluate(conn, offer, info_cfg, page_id, allow_simulated)
    blockers = ([f"no se pudo generar la página de venta: {page_err}"] if page_err else []) + ev["blockers"]
    publishable = not blockers
    pname = _clean(product.get("name") or _j(offer.get("offer_json"), {}).get("product_name") or f"oferta {offer_id}")
    checkout = str(offer.get("checkout_url") or "").strip()

    # anuncios: solo lo aprobado entra a ads/
    copies, images = [], []
    for a in ev["pieces"]:
        ok = a["approval"] == "aprobado" or (a["approval"] == "simulado" and allow_simulated)
        a["tracking_url"] = _track(checkout, a["asset_code"], offer_id, info_cfg) if a["kind"] != PAGE_KIND else ""
        if not ok:
            continue
        if a["kind"] == "ad_copy":
            copies.append({"asset_code": a["asset_code"], "ad_name": f"{pname} [{a['asset_code']}]",
                           "text": _j(a["text_json"], {}), "tracking_url": a["tracking_url"]})
        elif a["kind"] == "ad_image" and a.get("path") and Path(str(a["path"])).is_file():
            dest = kit_dir / "ads" / f"{a['asset_code']}{Path(str(a['path'])).suffix or '.png'}"
            shutil.copyfile(str(a["path"]), dest)
            images.append({"asset_code": a["asset_code"], "file": dest.name, "tracking_url": a["tracking_url"]})
    (kit_dir / "ads" / "copies.json").write_text(json.dumps(copies, ensure_ascii=False, indent=2), encoding="utf-8")
    kit = {"offer_id": offer_id, "product": pname, "publishable": publishable, "blockers": blockers, "warnings": ev["warnings"],
           "checkout_url": checkout, "guarantee_days": offer.get("guarantee_days"),
           "price": _money(offer.get("price"), offer.get("currency")), "generated_at": now_iso(),
           "assets": [{"asset_code": a["asset_code"], "kind": a["kind"], "variant": a["variant"], "status": a["status"],
                       "approval": a["approval"], "tracking_url": a["tracking_url"]} for a in ev["pieces"]]}
    (kit_dir / "kit.json").write_text(json.dumps(kit, ensure_ascii=False, indent=2), encoding="utf-8")

    n = [int(x) for x in (val(info_cfg, "audit.adset_ads_range", [3, 5]) or [3, 5])]
    guide = _guide_html(offer, pname, ev["pieces"], _plan_state(conn, offer_id), publishable, (n[0], n[1]) if len(n) == 2 else (3, 5))
    (kit_dir / "upload-guide.html").write_text(guide, encoding="utf-8")

    sections = [
        {"num": "01", "title": "Veredicto", "html": note_box(
            "Publicable: todas las condiciones se cumplen." if publishable else
            "No publicable: " + "; ".join(blockers[:3]) + ("..." if len(blockers) > 3 else ""), "teal" if publishable else "warn") +
            kpi_band([{"label": "Precio", "value": kit["price"]}, {"label": "Garantía", "value": f"{kit['guarantee_days']} días"},
                      {"label": "Textos aprobados", "value": str(len(copies))}, {"label": "Imágenes aprobadas", "value": str(len(images))}])},
        {"num": "02", "title": "Bloqueos", "html": table(["Motivo"], [[b] for b in blockers] or [["Sin bloqueos."]])},
        {"num": "03", "title": "Piezas", "html": table(["Código", "Tipo", "Aprobación", "URL de seguimiento"],
                                                       [[a["asset_code"], a["kind"], a["approval"], a["tracking_url"]] for a in ev["pieces"]])},
        {"num": "04", "title": "Avisos", "html": table(["Aviso"], [[w] for w in ev["warnings"]] or [["Sin avisos."]])},
    ]
    report = write_report(f"kit-info-{offer_id}", render_page(f"Kit de la oferta {offer_id} - {pname}", "KIT DE VENTA",
                                                             "Regla de publicabilidad: aprobaciones humanas vigentes, linter limpio y cobro real.",
                                                             sections), reports_dir)
    theme = HERE.parents[2] / "reportes" / "theme.css"
    for d in (Path(reports_dir), kit_dir):
        if theme.is_file() and not (d / "theme.css").exists():
            shutil.copyfile(theme, d / "theme.css")
    return {"publishable": publishable, "blockers": blockers, "dir": str(kit_dir), "report": str(report)}


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Kit de venta del infoproducto")
    ap.add_argument("--db")
    ap.add_argument("--offer", type=int, required=True)
    ap.add_argument("--data-dir", default=str(HERE / "intel-data"))
    ap.add_argument("--reports-dir", default=None)
    ap.add_argument("--allow-simulated", action="store_true")
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    try:
        res = build_kit(conn, a.offer, load_info_config(), Path(a.data_dir),
                        Path(a.reports_dir) if a.reports_dir else HERE.parents[2] / "reportes", a.allow_simulated)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["publishable"] else 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
