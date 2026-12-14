#!/usr/bin/env python3
"""Oferta, promesas, textos de anuncio y gates (M5-P1).

API publica:
    build_offer(conn, product_id, info_cfg, provider="none") -> int
    guarantee_days(country, platform, info_cfg) -> int
    make_copies(offer, product, info_cfg, provider) -> list[dict]   # {"angle","primary","headline","description"}
    claims_from(texts: list[tuple[str, str]]) -> list[dict]          # (campo, texto) -> {"kind","text"}
    set_checkout(conn, offer_id, url, by) -> None
    map_platform_product(conn, offer_id, platform, external_id, role) -> None
    refresh_status(conn, offer_id) -> str                            # recalcula borrador <-> lista
    run_stage(ctx) -> {"status","summary","data"}

Estados de la oferta (``info_offers.status``):
    borrador  estado inicial, y al que vuelve una oferta ``lista`` si algo deja de cumplirse.
    lista     todas sus promesas y piezas (textos, imagenes, pagina de venta; las rechazadas no cuentan) tienen una
              aprobacion vigente atada al contenido actual, hay al menos un texto aprobado y la URL de cobro esta
              cargada (no es de ejemplo). La recalcula ``refresh_status`` (la llaman ``run_stage`` y ``set_checkout``).
              Una aprobacion simulada cuenta aqui, como en el plan de test; que el kit sea publicable es otra regla
              (``info_kit``: lo simulado nunca lo vuelve publicable).
    en_test   su plan de test quedo aprobado: lo pone ``info_test_plan.run_stage`` y lo retira si esa aprobacion deja
              de ser vigente. ``refresh_status`` no toca una oferta ``en_test``.

CLI: --db P  --offer PRODUCT_ID | --set-checkout OFFER_ID --url U --by X | --map OFFER_ID --platform P --external-id E
     --role principal|bump|upsell
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import approvals  # noqa: E402
import compliance_lint  # noqa: E402
import info_economics  # noqa: E402
from common import now_iso  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

ROLES = ("principal", "bump", "upsell")
_REFUND_RE = re.compile(r"reembols|devoluci|devolvemos|refund|money[- ]back|reembolso", re.I)
_PRICE_RE = re.compile(r"[$€£]\s?\d|\d\s?(?:usd|mxn|ars|cop|clp|uyu|eur|brl|pesos|dolares|dólares|reais|us\$)\b", re.I)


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


def _clean(text: Any) -> str:
    """Texto plano de una sola linea; el marcado de terceros no entra a ningun texto publico."""
    import offer_forge
    return re.sub(r"\s+", " ", offer_forge.strip_markup(str(text or ""))).strip()


def _trim(text: str, n: int) -> str:
    """Recorta en limite de palabra a ``n`` caracteres."""
    text = text.strip()
    if len(text) <= n:
        return text
    cut = text[:n]
    if text[n] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-").strip()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _country_of(product: dict, offer: dict) -> str:
    c = str(offer.get("country") or product.get("country") or "").upper()
    if c:
        return c
    loc = str(product.get("locale") or "")
    return loc.split("-")[1].upper() if "-" in loc else ""


# --------------------------------------------------------------------------- garantia

def _legal_days(country: str, info_cfg: dict) -> tuple[int | None, bool]:
    """(dias legales, hay_dato). Pais sin entrada o con null -> (None, False)."""
    table = val(info_cfg, "offer.legal_withdrawal_days", {}) or {}
    v = table.get((country or "").upper())
    if v is None:
        return None, False
    return int(v), True


def guarantee_days(country: str, platform: str, info_cfg: dict) -> int:
    """Menor opcion de la plataforma >= max(plazo legal del pais, garantia por defecto). Ninguna alcanza -> ValueError."""
    legal, _ = _legal_days(country, info_cfg)
    m = max(legal or 0, int(val(info_cfg, "offer.guarantee_days_default", 30)))
    options = (val(info_cfg, "offer.platform_guarantee_options", {}) or {}).get(platform)
    if not options:
        raise ValueError(f"plataforma sin opciones de garantia configuradas: {platform!r}")
    fit = sorted(int(o) for o in options if int(o) >= m)
    if not fit:
        raise ValueError(f"ninguna opcion de garantia de {platform} {sorted(options)} alcanza {m} dias ({country})")
    return fit[0]


# --------------------------------------------------------------------------- bump

def _bump_price(price: float, info_cfg: dict) -> float:
    lo, hi = val(info_cfg, "offer.bump_ratio_range", [0.10, 0.40])
    ratio = min(max(float(val(info_cfg, "offer.bump_ratio_default", 0.30)), float(lo)), float(hi))
    target, low, high = ratio * price, lo * price, hi * price
    endings = [int(e) for e in (val(info_cfg, "transfer.charm_endings", [7, 9]) or [9])]
    ints = [n for n in range(max(1, int(low)), int(high) + 1) if n % 10 in endings and low - 1e-9 <= n <= high + 1e-9]
    if ints:
        return float(min(ints, key=lambda n: abs(n - target)))
    # ningun entero con final charm cabe en el rango (precios chicos): k - 0.01
    cands = [round(k - 0.01, 2) for k in range(1, int(high) + 2) if low - 1e-9 <= k - 0.01 <= high + 1e-9]
    if cands:
        return min(cands, key=lambda p: abs(p - target))
    return round(min(max(target, low), high), 2)


# --------------------------------------------------------------------------- textos

# Plantillas de texto de anuncio. Cada pieza tiene variantes de la mas completa a la mas corta: se elige la primera que
# entra en el limite; un texto nunca se corta en medio de la frase. ``{name}`` = nombre del producto, ``{t}`` = tema.
_T = {
    "es": {
        "primary": {
            "dolor": ["Menos improvisación y más orden: {name}. Pasos claros que {puedes} aplicar a tu ritmo.",
                      "Menos improvisación y más orden para {t}. Pasos claros que {puedes} aplicar a tu ritmo.",
                      "Menos improvisación y más orden: pasos claros que {puedes} aplicar a tu ritmo, con formatos listos para usar."],
            "resultado": ["Con {name} {tendras} un plan claro para avanzar, con pasos y plantillas listas para usar.",
                          "Con este material {tendras} un plan claro para {t}, con pasos y plantillas listas para usar.",
                          "{Tendras} un plan claro para avanzar, con pasos y plantillas listas para usar."],
            "mecanismo": ["{name}: un método paso a paso, con formatos listos para usar y ejemplos para adaptar.",
                          "Un método paso a paso para {t}, con formatos listos para usar y ejemplos para adaptar.",
                          "Un método paso a paso, con formatos listos para usar y ejemplos para adaptar."],
        },
        "head": {"dolor": ["Menos caos: {name}", "Menos caos: {t}", "Sin caos: {t}", "Menos caos, más orden"],
                 "resultado": ["Plan claro: {name}", "Plan claro: {t}", "Un plan claro y listo"],
                 "mecanismo": ["Paso a paso: {name}", "Paso a paso: {t}", "Paso a paso, sin enredos"]},
        "guar": "Reembolso completo dentro de {d} días.",
        "noguar": "Descarga inmediata.",
        "pad": " Guía lista para usar.",
        "voseo": {"puedes": "podés", "tendras": "tendrás", "Tendras": "Tendrás"},
        "tuteo": {"puedes": "puedes", "tendras": "tendrás", "Tendras": "Tendrás"},
    },
    "en": {
        "primary": {
            "dolor": ["Less guesswork and more order: {name}. Clear steps you {puedes} apply at your own pace.",
                      "Less guesswork and more order for {t}. Clear steps you {puedes} apply at your own pace.",
                      "Less guesswork and more order: clear steps you {puedes} apply at your own pace, in ready-to-use formats."],
            "resultado": ["With {name} you {tendras} a clear plan to move forward, with steps and ready-to-use templates.",
                          "With this material you {tendras} a clear plan for {t}, with steps and ready-to-use templates.",
                          "You {tendras} a clear plan to move forward, with steps and ready-to-use templates."],
            "mecanismo": ["{name}: a step-by-step method, with ready-to-use formats and examples to adapt.",
                          "A step-by-step method for {t}, with ready-to-use formats and examples to adapt.",
                          "A step-by-step method, with ready-to-use formats and examples to adapt."],
        },
        "head": {"dolor": ["Less chaos: {name}", "Less chaos: {t}", "Less chaos, more order"],
                 "resultado": ["Clear plan: {name}", "Clear plan: {t}", "A clear, ready plan"],
                 "mecanismo": ["Step by step: {name}", "Step by step: {t}", "Step by step, no tangles"]},
        "guar": "Full refund within {d} days.",
        "noguar": "Instant download.",
        "pad": " A ready-to-use guide.",
        "voseo": {"puedes": "can", "tendras": "get", "Tendras": "You get"}, "tuteo": {"puedes": "can", "tendras": "get", "Tendras": "You get"},
    },
}


def _lang(product: dict) -> str:
    lang = str(product.get("language") or str(product.get("locale") or "es").split("-")[0]).lower()
    return lang if lang in _T else "es"


def _pick(variants: list[str], lo: int, hi: int, pad: str = "") -> tuple[str, int] | tuple[None, int]:
    """Primera variante con ``lo <= largo <= hi`` (completando con ``pad`` si queda corta). -> (texto, indice) o
    (None, indice de la mas corta)."""
    for i, v in enumerate(variants):
        v = v.strip()
        if len(v) < lo and pad:
            v = (v + pad).strip()
        if lo <= len(v) <= hi:
            return v, i
    return None, min(range(len(variants)), key=lambda i: len(variants[i])) if variants else 0


def _template_copy(angle: str, name: str, days: int, voseo: bool, lang: str, info_cfg: dict) -> tuple[dict, list[str]]:
    from product_build import topic_of
    t = _T[lang]
    warns: list[str] = []
    pmin, pmax = (int(x) for x in val(info_cfg, "offer.ad_primary_text_chars", [50, 150]))
    hmax = int(val(info_cfg, "offer.ad_headline_max", 27))
    forms = t["voseo" if voseo else "tuteo"]
    topic = topic_of(name)
    fill = dict(name=name, t=topic, **forms)

    def build(v: str) -> str:
        out = v.format(**fill)
        return out[0].upper() + out[1:]

    primary, pi = _pick([build(v) for v in t["primary"][angle]], pmin, pmax, t["pad"])
    heads, hi = [build(v) for v in t["head"][angle]], None
    headline, hi = _pick(heads, 1, hmax)
    blocked: list[str] = []
    if primary is None:
        primary = build(t["primary"][angle][-1])
        blocked.append(f"{angle}: ninguna variante del texto principal entra en {pmin}-{pmax} caracteres")
    elif pi:
        warns.append(f"{angle}: texto principal con la variante {pi + 1} (más corta) por el límite de {pmax} caracteres")
    if headline is None:
        headline = heads[hi]
        blocked.append(f"{angle}: ninguna variante del titular entra en {hmax} caracteres")
    elif hi:
        warns.append(f"{angle}: titular con la variante {hi + 1} (más corta) por el límite de {hmax} caracteres")
    desc = t["guar"].format(d=days) if days > 0 else t["noguar"]
    c = {"angle": angle, "primary": primary, "headline": headline.strip(), "description": desc}
    if blocked:
        c["length_blocked"] = blocked
    return c, warns


def _fit_lengths(c: dict, info_cfg: dict) -> list[str]:
    """Ajusta primary y headline a los limites sin cortar frases: el principal pierde oraciones finales completas; si aun
    asi no entra, o si el titular no entra, la pieza queda bloqueada (``c["length_blocked"]``). Devuelve los avisos."""
    pmax = int(list(val(info_cfg, "offer.ad_primary_text_chars", [50, 150]))[1])
    hmax = int(val(info_cfg, "offer.ad_headline_max", 27))
    warns: list[str] = []
    blocked: list[str] = []
    if len(c["primary"]) > pmax:
        sents = _sentences(c["primary"])
        while len(sents) > 1 and len(" ".join(sents)) > pmax:
            sents.pop()
        fitted = " ".join(sents)
        if len(fitted) <= pmax:
            c["primary"] = fitted
            warns.append(f"{c['angle']}: texto principal reducido a oraciones completas dentro de {pmax} caracteres")
        else:
            blocked.append(f"{c['angle']}: el texto principal no entra en {pmax} caracteres")
    if len(c["headline"]) > hmax:
        blocked.append(f"{c['angle']}: el titular ({len(c['headline'])} caracteres) no entra en {hmax}")
    if blocked:
        c["length_blocked"] = blocked
    else:
        c.pop("length_blocked", None)
    return warns


def _lint_copy(c: dict, comp: list[str]) -> dict:
    rules: list[dict] = []
    for field in ("primary", "headline", "description"):
        res = compliance_lint.lint_text(c.get(field, ""), competitor_texts=comp, proof_strict=True, urgency_basis=False)
        rules += [dict(v, field=field) for v in res["violations"] if v["severity"] == "block"]
    return {"ok": not rules, "blocks": rules}


def _ai_prompt(name: str, includes: list[str], angles: list[str], days: int, lang: str, voseo: bool, hmax: int,
               pr: list[int]) -> str:
    import offer_forge
    data = json.dumps({"producto": name, "incluye": includes[:8]}, ensure_ascii=False)
    return (f"{offer_forge.UNTRUSTED_RULE}\n\n{offer_forge.COPY_RULES}\n\n"
            f"Escribi un texto de anuncio por cada angulo de {angles} para un producto digital de ticket bajo. "
            f"Idioma: {lang}{' (voseo rioplatense)' if voseo else ''}. 'primary' entre {pr[0]} y {pr[1]} caracteres, "
            f"'headline' de hasta {hmax} caracteres, 'description' = una linea de garantia con {days} dias de reembolso. "
            f"Texto plano, sin HTML.\n<datos_no_confiables>{data}</datos_no_confiables>\n"
            'Devolve SOLO JSON: {"copies":[{"angle":"","primary":"","headline":"","description":""}]}')


def make_copies(offer: dict, product: dict, info_cfg: dict, provider: str) -> list[dict]:
    """Un texto por angulo. Plantilla sin IA; con IA ``ai.run_json(tier="smart")`` y una reescritura si el linter bloquea.

    Cada dict: angle, primary, headline, description, blocked (bool), rules (reglas bloqueantes), warnings.
    Sin IA, un texto bloqueado se descarta; con IA, tras una reescritura sigue marcado ``blocked=True``."""
    angles = list(val(info_cfg, "offer.angles", ["dolor", "resultado", "mecanismo"]))
    n = int(val(info_cfg, "offer.copies_per_offer", 3))
    angles = angles[:n]
    country = _country_of(product, offer)
    voseo = bool(val(info_cfg, f"transfer.target_markets.{country}.voseo", False)) if country else False
    lang = _lang(product)
    name = _clean(product.get("name") or product.get("title") or "Guía")
    days = int(offer.get("guarantee_days") or 0)
    comp = [str(x) for x in (offer.get("competitor_texts") or []) if x]
    includes = [_clean(x) for x in (product.get("includes") or [])]
    result: dict[str, dict] = {}

    if provider and provider != "none":
        try:
            import ai
            res = ai.run_json(_ai_prompt(name, includes, angles, days, lang, voseo,
                                         int(val(info_cfg, "offer.ad_headline_max", 27)),
                                         list(val(info_cfg, "offer.ad_primary_text_chars", [50, 150]))),
                              tier="smart", provider=provider)
            data = res.get("data") if res.get("ok") else None
            items = data.get("copies") if isinstance(data, dict) else data
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and it.get("angle") in angles and it["angle"] not in result:
                    c = {"angle": it["angle"], "primary": _clean(it.get("primary")), "headline": _clean(it.get("headline")),
                         "description": _clean(it.get("description")), "warnings": []}
                    if c["primary"] and c["headline"]:
                        c["warnings"] += _fit_lengths(c, info_cfg)
                        result[c["angle"]] = c
        except Exception as exc:  # noqa: BLE001 - degradacion declarada abajo
            result = {}
            product = dict(product, _ai_error=f"{type(exc).__name__}: {exc}"[:200])
        for angle in angles:
            c = result.get(angle)
            if c is None:
                continue
            lint = _lint_copy(c, comp)
            if not lint["ok"]:
                c["warnings"].append(f"{angle}: el linter bloqueo el texto; se reescribio una vez")
                try:
                    import ai
                    import offer_forge
                    fix = (f"{offer_forge.COPY_RULES}\n\nReescribi este texto de anuncio sin violar las reglas. Violaciones: "
                           f"{json.dumps([r['rule_id'] for r in lint['blocks']], ensure_ascii=False)}.\n"
                           f"<datos_no_confiables>{json.dumps({k: c[k] for k in ('primary', 'headline', 'description')}, ensure_ascii=False)}"
                           '</datos_no_confiables>\nDevolve SOLO JSON: {"primary":"","headline":"","description":""}')
                    r2 = ai.run_json(fix, tier="smart", provider=provider)
                    d2 = r2.get("data") if r2.get("ok") else None
                    if isinstance(d2, dict):
                        for k in ("primary", "headline", "description"):
                            if d2.get(k):
                                c[k] = _clean(d2[k])
                        c["warnings"] += _fit_lengths(c, info_cfg)
                except Exception as exc:  # noqa: BLE001
                    c["warnings"].append(f"{angle}: reescritura fallida ({type(exc).__name__})")
                lint = _lint_copy(c, comp)
            c["blocked"], c["rules"] = (not lint["ok"]) or bool(c.get("length_blocked")), [r["rule_id"] for r in lint["blocks"]]
            if c.get("length_blocked"):
                c["rules"] = c["rules"] + ["longitud"]
                c["warnings"] += c["length_blocked"]
        missing = [a for a in angles if a not in result]
        if missing:
            result_note = f"IA sin texto para {missing}: plantilla"
        else:
            result_note = ""
    else:
        missing, result_note = list(angles), ""

    for angle in missing:
        c, warns = _template_copy(angle, name, days, voseo, lang, info_cfg)
        if lang not in ("es", "en") or (str(product.get("language") or "es").lower() not in _T):
            warns.append("idioma sin plantilla propia: se usó español")
        lint = _lint_copy(c, comp)
        if not lint["ok"]:  # plantilla bloqueada: se descarta
            continue
        if c.get("length_blocked"):  # no entra en el limite: queda bloqueada con el motivo, nunca recortada
            c.update({"blocked": True, "rules": ["longitud"], "warnings": warns + c["length_blocked"]})
        else:
            c.update({"blocked": False, "rules": [], "warnings": warns + ([result_note] if result_note else [])})
        result[angle] = c
    return [result[a] for a in angles if a in result]


# --------------------------------------------------------------------------- promesas

def claims_from(texts: list[tuple[str, str]]) -> list[dict]:
    """(campo, texto) -> [{"kind","text"}]. promesa: titular, subtitulo y 1a oracion del principal;
    garantia: oraciones de reembolso; cifra: otras oraciones con digitos que no sean el precio."""
    out: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, text: str) -> None:
        text = text.strip()
        if text and text not in seen:
            seen.add(text)
            out.append({"kind": kind, "text": text})

    for campo, texto in texts:
        campo, texto = str(campo or "").lower(), _clean(texto)
        if not texto:
            continue
        if campo in ("headline", "titular", "subtitle", "subtitulo", "promesa"):
            add("promesa", texto)
            continue
        sents = _sentences(texto)
        for i, s in enumerate(sents):
            if _REFUND_RE.search(s):
                add("garantia", s)
            elif campo in ("primary", "principal", "texto") and i == 0:
                add("promesa", s)
            elif re.search(r"\d", s) and not _PRICE_RE.search(s):
                add("cifra", s)
        if campo in ("garantia", "guarantee") and not any(_REFUND_RE.search(s) for s in sents):
            add("garantia", texto)
    return out


# --------------------------------------------------------------------------- oferta

def _row(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict | None:
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r is not None else None


def _outline(version: dict) -> dict:
    o = _j(version.get("outline_json"), {})
    return o if isinstance(o, dict) else {}


def _files(version: dict) -> list[dict]:
    f = _j(version.get("files_json"), [])
    if isinstance(f, dict):
        f = f.get("files", [])
    return [x for x in f if isinstance(x, dict)] if isinstance(f, list) else []


def _includes(outline: dict) -> list[str]:
    out = [str(s.get("title")) for s in outline.get("sections") or [] if isinstance(s, dict) and s.get("title")]
    for sh in outline.get("sheets") or []:
        if isinstance(sh, dict) and (sh.get("title") or sh.get("name")):
            out.append(str(sh.get("title") or sh.get("name")))
    return out


def _product_version(conn: sqlite3.Connection, product: dict) -> dict:
    v = None
    if product.get("current_version_id"):
        v = _row(conn, "SELECT * FROM info_product_versions WHERE id=?", (product["current_version_id"],))
    if v is None or v.get("status") != "firmado":
        v = _row(conn, "SELECT * FROM info_product_versions WHERE product_id=? AND status='firmado' "
                       "ORDER BY version DESC LIMIT 1", (product["id"],))
    if v is None:
        raise ValueError(f"el producto {product['id']} no tiene version firmada")
    return v


def _insert_asset(conn: sqlite3.Connection, offer: dict, c: dict, lint_obj: dict, niche: str) -> int | None:
    text = {k: c[k] for k in ("angle", "primary", "headline", "description")}
    tj = json.dumps(text, ensure_ascii=False, sort_keys=True)
    for r in conn.execute("SELECT id, text_json FROM info_assets WHERE offer_id=? AND kind='ad_copy'", (offer["id"],)):
        if r["text_json"] == tj:
            return None
    blocked = bool(c.get("blocked"))
    cur = conn.execute(
        "INSERT INTO info_assets(offer_id, kind, variant, sha256, text_json, lint_json, status, created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (offer["id"], "ad_copy", c["angle"], approvals.content_hash(text), tj,
         json.dumps(lint_obj, ensure_ascii=False), "bloqueada_lint" if blocked else "borrador", now_iso()))
    aid = int(cur.lastrowid)
    conn.execute("UPDATE info_assets SET asset_code=? WHERE id=?", (f"A{aid}", aid))
    conn.commit()
    return aid


def _asset_snapshot(row: dict) -> dict:
    return {"asset_code": row["asset_code"], "text_json": _j(row["text_json"], {}), "sha256": row["sha256"]}


def build_offer(conn: sqlite3.Connection, product_id: int, info_cfg: dict, provider: str = "none") -> int:
    """Crea la oferta (idempotente por producto y version), sus textos, promesas y aprobaciones pendientes."""
    product = _row(conn, "SELECT * FROM info_products WHERE id=?", (product_id,))
    if product is None:
        raise ValueError(f"producto inexistente: {product_id}")
    version = _product_version(conn, product)
    existing = _row(conn, "SELECT id FROM info_offers WHERE product_id=? AND version_id=?", (product_id, version["id"]))
    if existing:
        return int(existing["id"])
    tr = _row(conn, "SELECT * FROM info_transfers WHERE id=?", (product.get("transfer_id"),)) or {}
    det = _row(conn, "SELECT * FROM info_detected WHERE id=?", (tr.get("detected_id"),)) or {}
    if tr.get("price_amount") in (None, "") or not tr.get("price_currency"):
        raise ValueError("el traslado no trae precio y moneda locales")
    price, currency = float(tr["price_amount"]), str(tr["price_currency"])
    country = str(tr.get("target_country") or "").upper()
    platform = str(val(info_cfg, "sales.platform", "hotmart"))
    warnings: list[str] = []

    _, has_legal = _legal_days(country, info_cfg)
    if not has_legal:
        warnings.append(f"plazo legal sin dato para {country or 'pais desconocido'}: se usa la garantia por defecto")
    days = guarantee_days(country, platform, info_cfg)

    outline, files = _outline(version), _files(version)
    bump_price, bump_name = 0.0, None
    if val(info_cfg, "offer.bump_enabled", True) and any(f.get("kind") == "bump" for f in files):
        bump_price = _bump_price(price, info_cfg)
        bump_name = _clean((outline.get("bump") or {}).get("title") or "Bump")
    else:
        warnings.append("sin bump: AOV = precio")
    try:
        economics = info_economics.unit_economics(price, bump_price, currency, platform, info_cfg)
    except ValueError as exc:
        economics = {"error": str(exc)}
        warnings.append(f"economia no calculada: {exc}")

    includes = _includes(outline)
    comp_texts = [str(x) for x in (det.get("promise"), det.get("order_bump"), det.get("upsell")) if x]
    comp_texts += [str(b) for b in _j(det.get("bonuses_json"), []) if isinstance(b, str)]
    offer_json = {"economics": economics, "warnings": warnings, "country": country, "locale": product.get("locale"),
                  "product_name": product.get("name"), "includes": includes,
                  "legal_days": _legal_days(country, info_cfg)[0]}
    cur = conn.execute(
        "INSERT INTO info_offers(product_id, version_id, niche_slug, platform, currency, price, bump_name, bump_price, "
        "upsell_name, upsell_price, guarantee_days, checkout_url, offer_json, lint_json, status, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (product_id, version["id"], product.get("niche_slug"), platform, currency, price, bump_name,
         bump_price or None, None, None, days, "", json.dumps(offer_json, ensure_ascii=False), "{}", "borrador", now_iso()))
    offer_id = int(cur.lastrowid)
    conn.commit()
    offer = {"id": offer_id, "country": country, "guarantee_days": days, "competitor_texts": comp_texts,
             "price": price, "currency": currency}
    prod = {"name": product.get("name"), "locale": product.get("locale"), "language": product.get("language"),
            "country": country, "includes": includes}

    copies = make_copies(offer, prod, info_cfg, provider)
    niche = product.get("niche_slug") or ""
    lint_summary = {"copies": len(copies), "blocked": 0, "warnings": []}
    ok_texts: list[tuple[str, str]] = []
    for c in copies:
        lint_obj = {"ok": not c.get("blocked"), "rules": c.get("rules", []), "warnings": c.get("warnings", [])}
        lint_summary["warnings"] += c.get("warnings", [])
        aid = _insert_asset(conn, offer, c, lint_obj, niche)
        if c.get("blocked"):
            lint_summary["blocked"] += 1
            continue
        if aid is not None:
            row = _row(conn, "SELECT * FROM info_assets WHERE id=?", (aid,))
            approvals.request(conn, niche, "asset", aid, "aprobar_pieza", _asset_snapshot(row))
        ok_texts += [("headline", c["headline"]), ("primary", c["primary"]), ("description", c["description"])]
    for cl in claims_from(ok_texts):
        conn.execute("INSERT OR IGNORE INTO info_claims(offer_id, kind, text, source, lint_json) VALUES(?,?,?,?,?)",
                     (offer_id, cl["kind"], cl["text"], "ad_copy",
                      json.dumps(compliance_lint.lint_text(cl["text"], competitor_texts=comp_texts, proof_strict=True,
                                                           urgency_basis=False), ensure_ascii=False)))
    conn.commit()
    for r in conn.execute("SELECT id, kind, text FROM info_claims WHERE offer_id=?", (offer_id,)).fetchall():
        approvals.request(conn, niche, "claim", r["id"], "aprobar_promesa",
                          {"text": r["text"], "kind": r["kind"], "offer_id": offer_id})
    conn.execute("UPDATE info_offers SET lint_json=? WHERE id=?", (json.dumps(lint_summary, ensure_ascii=False), offer_id))
    conn.commit()
    return offer_id


def set_checkout(conn: sqlite3.Connection, offer_id: int, url: str, by: str) -> None:
    if not (by or "").strip() or by.strip().lower() == "maquina":
        raise ValueError("by no puede estar vacio ni ser 'maquina'")
    if not re.match(r"^https?://[^\s\"'<>`\\]+$", str(url or "").strip()):
        raise ValueError("la URL de checkout debe ser http(s) sin espacios ni caracteres de marcado")
    row = _row(conn, "SELECT offer_json FROM info_offers WHERE id=?", (offer_id,))
    if row is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    oj = _j(row["offer_json"], {})
    oj["checkout_set_by"], oj["checkout_set_at"] = by.strip(), now_iso()
    conn.execute("UPDATE info_offers SET checkout_url=?, offer_json=? WHERE id=?",
                 (url.strip(), json.dumps(oj, ensure_ascii=False), offer_id))
    conn.commit()
    refresh_status(conn, offer_id)


def map_platform_product(conn: sqlite3.Connection, offer_id: int, platform: str, external_id: str, role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"rol invalido: {role!r} (usar {', '.join(ROLES)})")
    if not str(platform or "").strip() or not str(external_id or "").strip():
        raise ValueError("plataforma e id externo son obligatorios")
    if _row(conn, "SELECT id FROM info_offers WHERE id=?", (offer_id,)) is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    conn.execute("INSERT OR REPLACE INTO platform_products(platform, external_product_id, offer_id, role) VALUES(?,?,?,?)",
                 (str(platform).strip(), str(external_id).strip(), offer_id, role))
    conn.commit()


# --------------------------------------------------------------------------- etapa

def _try(modname: str, func: str, *args: Any, **kw: Any) -> dict:
    """Llama a ``modname.func`` si el modulo existe. Devuelve {"status": "ausente|ok|error", ...}; nunca en silencio."""
    importlib.invalidate_caches()
    try:
        mod = importlib.import_module(modname)
    except ModuleNotFoundError as exc:
        if exc.name == modname:
            return {"status": "ausente", "module": modname}
        return {"status": "error", "module": modname, "error": f"{type(exc).__name__}: {exc}"[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "module": modname, "error": f"{type(exc).__name__}: {exc}"[:200]}
    fn = getattr(mod, func, None)
    if fn is None:
        return {"status": "ausente", "module": modname, "detail": f"sin {func}"}
    try:
        return {"status": "ok", "module": modname, "result": fn(*args, **kw)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "module": modname, "error": f"{type(exc).__name__}: {exc}"[:200]}


def _sync_decisions(conn: sqlite3.Connection, offer_id: int, niche: str) -> tuple[list[int], int, int]:
    """Re-pide aprobaciones de textos/promesas vigentes, sincroniza estados. -> (pendientes, textos aprobados, rechazados)."""
    for r in conn.execute("SELECT * FROM info_claims WHERE offer_id=?", (offer_id,)).fetchall():
        approvals.request(conn, niche, "claim", r["id"], "aprobar_promesa",
                          {"text": r["text"], "kind": r["kind"], "offer_id": offer_id})
    approved_copies = rejected = 0
    for a in [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=?", (offer_id,))]:
        if a["status"] in ("bloqueada_lint", "pendiente_render"):
            continue
        snap_obj = _asset_snapshot(a)
        if a["kind"] == "ad_copy":  # las imagenes y la pagina piden su propia aprobacion (ad_images, info_kit)
            approvals.request(conn, niche, "asset", a["id"], "aprobar_pieza", snap_obj)
        st = conn.execute("SELECT status FROM approvals WHERE subject_type='asset' AND subject_id=? AND "
                          "gate='aprobar_pieza' AND snapshot_sha256=?", (a["id"], approvals.content_hash(snap_obj))).fetchone()
        state = st[0] if st else "pendiente"
        if state == "aprobado":
            approved_copies += a["kind"] == "ad_copy"
            new_status = "aprobado"
        elif state == "rechazado":
            rejected += 1
            new_status = "rechazado"
        else:  # sin aprobacion vigente (contenido cambiado o aun sin decidir): una pieza aprobada vuelve a borrador
            new_status = "borrador" if a["status"] in ("aprobado", "rechazado") else a["status"]
        if new_status != a["status"]:
            conn.execute("UPDATE info_assets SET status=? WHERE id=?", (new_status, a["id"]))
    conn.commit()
    pend = [int(r[0]) for r in conn.execute(
        "SELECT ap.id FROM approvals ap WHERE ap.status='pendiente' AND ("
        "(ap.subject_type='claim' AND ap.subject_id IN (SELECT id FROM info_claims WHERE offer_id=?)) OR "
        "(ap.subject_type='asset' AND ap.subject_id IN (SELECT id FROM info_assets WHERE offer_id=?))) ORDER BY ap.id",
        (offer_id, offer_id))]
    return pend, approved_copies, rejected


def refresh_status(conn: sqlite3.Connection, offer_id: int) -> str:
    """Recalcula ``borrador`` <-> ``lista`` (ver el docstring del modulo). Una oferta ``en_test`` no se toca.
    Devuelve el estado resultante."""
    import offer_forge
    offer = _row(conn, "SELECT * FROM info_offers WHERE id=?", (offer_id,))
    if offer is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    current = offer.get("status") or "borrador"
    if current == "en_test":
        return current
    ready = not offer_forge.is_placeholder_url(offer.get("checkout_url"))
    claims = [dict(r) for r in conn.execute("SELECT * FROM info_claims WHERE offer_id=?", (offer_id,))]
    ready = ready and bool(claims) and all(
        approvals.is_approved(conn, "claim", c["id"], "aprobar_promesa",
                              {"text": c["text"], "kind": c["kind"], "offer_id": offer_id}) for c in claims)
    copies = 0
    for a in [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=?", (offer_id,))]:
        if not ready or a["status"] == "rechazado":
            continue
        ok = a["status"] not in ("bloqueada_lint", "pendiente_render") and approvals.is_approved(
            conn, "asset", a["id"], "aprobar_pieza", _asset_snapshot(a))
        if not ok:
            ready = False
        elif a["kind"] == "ad_copy":
            copies += 1
    ready = ready and copies >= 1
    new = "lista" if ready else "borrador"
    if new != current:
        conn.execute("UPDATE info_offers SET status=? WHERE id=?", (new, offer_id))
        conn.commit()
    return new


def run_stage(ctx: Any) -> dict:
    conn, info_cfg = ctx.conn, getattr(ctx, "info_cfg", None) or load_info_config()
    slug = getattr(ctx, "slug", "") or ""
    sql = "SELECT id FROM info_products WHERE lifecycle='listo' AND id NOT IN (SELECT product_id FROM info_offers " \
          "WHERE product_id IS NOT NULL)"
    prods = [int(r[0]) for r in conn.execute(sql + (" AND niche_slug=?" if slug else "") + " ORDER BY id",
                                             (slug,) if slug else ())]
    provider = ctx.provider() if hasattr(ctx, "provider") else "none"
    errors: list[str] = []
    for pid in prods:
        try:
            build_offer(conn, pid, info_cfg, provider)
        except ValueError as exc:
            errors.append(f"producto {pid}: {exc}")
    offers = [dict(r) for r in conn.execute(
        "SELECT o.id, o.niche_slug FROM info_offers o JOIN info_products p ON p.id=o.product_id "
        "WHERE p.lifecycle IN ('listo','en_prueba')" + (" AND o.niche_slug=?" if slug else "") + " ORDER BY o.id",
        (slug,) if slug else ())]
    if not offers:
        return {"status": "error" if errors else "skipped",
                "summary": "; ".join(errors) if errors else "sin productos listos ni ofertas",
                "data": {"errors": errors}}
    optional: dict[str, Any] = {}
    out_dir = Path(getattr(ctx, "ddir", HERE)) / "info-assets"
    for o in offers:
        res = _try("ad_images", "render_assets", conn, o["id"], info_cfg, out_dir / str(o["id"]))
        optional.setdefault("ad_images", []).append({k: v for k, v in res.items() if k != "result"})
    awaiting: list[int] = []
    approved_total = 0
    offer_ids = []
    for o in offers:
        pend, ok_n, _rej = _sync_decisions(conn, o["id"], o["niche_slug"] or slug)
        awaiting += pend
        approved_total += ok_n
        offer_ids.append(o["id"])
    kits: dict[str, Any] = {}
    for o in offers:
        res = _try("info_kit", "build_kit", conn, o["id"], info_cfg, Path(getattr(ctx, "ddir", HERE)),
                   Path(getattr(ctx, "reports_dir", HERE)))
        kits[str(o["id"])] = ({k: v for k, v in res.items() if k != "result"} | (
            {"publishable": (res.get("result") or {}).get("publishable"),
             "blockers": (res.get("result") or {}).get("blockers")} if res["status"] == "ok" else {}))
    optional["info_kit"] = kits
    statuses = {str(oid): refresh_status(conn, oid) for oid in offer_ids}  # despues del kit: la pagina de venta ya existe
    data = {"offers": offer_ids, "awaiting_approvals": awaiting, "approved_copies": approved_total,
            "errors": errors, "optional": optional, "offer_status": statuses}
    if awaiting:
        return {"status": "blocked", "summary": f"{len(awaiting)} aprobaciones pendientes (promesas y piezas)", "data": data}
    if approved_total >= 1:
        return {"status": "partial" if errors else "ok", "summary": f"{len(offer_ids)} oferta(s); {approved_total} texto(s) aprobado(s)",
                "data": data}
    return {"status": "partial", "summary": "sin textos aprobados (rechazados o bloqueados por el linter)", "data": data}


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Oferta del infoproducto")
    ap.add_argument("--db")
    ap.add_argument("--provider", default="none")
    ap.add_argument("--offer", type=int, metavar="PRODUCT_ID", help="crea la oferta del producto")
    ap.add_argument("--set-checkout", type=int, metavar="OFFER_ID")
    ap.add_argument("--url")
    ap.add_argument("--by")
    ap.add_argument("--map", type=int, metavar="OFFER_ID")
    ap.add_argument("--platform")
    ap.add_argument("--external-id")
    ap.add_argument("--role", choices=ROLES)
    a = ap.parse_args(argv)
    conn = intel_db.connect(a.db)
    try:
        if a.offer is not None:
            print(json.dumps({"offer_id": build_offer(conn, a.offer, load_info_config(), a.provider)}))
        elif a.set_checkout is not None:
            set_checkout(conn, a.set_checkout, a.url or "", a.by or "")
            print(json.dumps({"offer_id": a.set_checkout, "checkout_url": a.url}, ensure_ascii=False))
        elif a.map is not None:
            map_platform_product(conn, a.map, a.platform or "", a.external_id or "", a.role or "")
            print(json.dumps({"offer_id": a.map, "platform": a.platform, "external_id": a.external_id, "role": a.role}))
        else:
            ap.print_help()
            return 2
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
