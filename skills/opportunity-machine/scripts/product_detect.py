#!/usr/bin/env python3
"""M1-P1: deteccion determinista de infoproductos de compra directa (etapa ``detect`` del perfil infoproducto).

API publica:
    checkout_platform(url, cfg) -> (plataforma, confianza) | (None, "")
    extract_syllabus(text, cfg) -> [renglones cortos tras un header de temario]
    classify(evidence, cfg) -> {"is_infoproduct", "confidence", "reasons"}
    detect_niche(conn, niche_slug, info_cfg, data_dir, provider="none") -> {"detected", "infoproducts", "ids", ...}
    run_stage(ctx) -> {"status", "summary", "data"}

Todo umbral sale de ``infoproduct.config.json`` (seccion ``detect``). El texto de landings y anuncios es dato no
confiable: aqui solo se compara y se guarda, nunca se ejecuta ni se interpola como instruccion.
CLI: python product_detect.py --niche S [--db] [--data-dir] [--provider none] [--list] | --discard ID --by N --note T
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO_ROOT, now_iso  # noqa: E402
from info_config import load_info_config, val  # noqa: E402
from info_economics import to_usd  # noqa: E402

_BULLET_RE = re.compile(r"^\s*(?:[•\-\*–·]|\d{1,2}[.)])\s+")
_RECURRING = ("monthly", "yearly", "annual", "annually")
_USD = ("USD", "US$", "U$S")


# ----------------------------------------------------------------------------- plataforma de checkout

def _host_path(url: str) -> tuple[str, str]:
    try:
        p = urlsplit(url if "//" in url else "//" + url)
        host = (p.hostname or "").lower()
    except ValueError:
        return "", ""
    return host, host + (p.path or "")


def _pattern_matches(host: str, hostpath: str, pattern: str) -> bool:
    pat = (pattern or "").strip().lower().lstrip(".")
    if not pat or not host:
        return False
    return host == pat or host.endswith("." + pat) or hostpath.startswith(pat)


def checkout_platform(url: str, cfg: dict) -> tuple[str | None, str]:
    """(plataforma, confianza) de la primera entrada de ``detect.checkout_domains`` que coincide; (None, "") si no hay."""
    host, hostpath = _host_path(str(url or "").strip())
    if not host:
        return None, ""
    for item in val(cfg, "detect.checkout_domains", []) or []:
        if _pattern_matches(host, hostpath, item.get("pattern", "")):
            return item.get("platform"), str(item.get("confidence", ""))
    return None, ""


# ----------------------------------------------------------------------------- temario

def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).casefold().replace("’", "'")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip(" :.-")


def _lined_text(html: str) -> str:
    """HTML -> texto con un renglon por bloque; los <li> salen con viñeta y cada lista termina con renglon vacio."""
    h = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1\s*>", " ", html or "")
    h = re.sub(r"\s+", " ", h)  # los saltos del fuente no cuentan; solo los de bloque
    h = re.sub(r"(?i)<li\b[^>]*>", "\n• ", h)
    h = re.sub(r"(?i)</(ul|ol)\s*>", "\n\n", h)
    h = re.sub(r"(?i)<(br|/p|/div|/h[1-6]|/tr|/section|/header|/footer|/label|/a|/button)\b[^>]*>", "\n", h)
    h = re.sub(r"(?i)<(p|div|h[1-6]|tr|section|ul|ol|table)\b[^>]*>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", html_lib.unescape(x)).strip() for x in h.split("\n")]
    return "\n".join(lines)


def extract_syllabus(text: str, cfg: dict) -> list[str]:
    """Renglones de 3 a 120 caracteres que siguen a un header de ``detect.syllabus_headers``.
    Con viñetas: solo las viñetas consecutivas. Sin viñetas: renglones hasta el primer vacio. Maximo ``syllabus_max_items``."""
    headers = [_fold(h) for h in val(cfg, "detect.syllabus_headers", []) or [] if str(h).strip()]
    max_items = int(val(cfg, "detect.syllabus_max_items", 15) or 15)
    lines = str(text or "").split("\n")
    for i, raw in enumerate(lines):
        f = _fold(_BULLET_RE.sub("", raw))
        if not f or len(raw) > 80 or not any(f == h or f.startswith(h + " ") for h in headers):
            continue
        items: list[str] = []
        bullet_mode: bool | None = None
        for nxt in lines[i + 1:]:
            nxt = nxt.strip()
            if not nxt:
                if items:
                    break
                continue
            is_b = bool(_BULLET_RE.match(nxt))
            if bullet_mode is None:
                bullet_mode = is_b
            if is_b != bullet_mode:
                break
            item = _BULLET_RE.sub("", nxt).strip()
            if 3 <= len(item) <= 120:
                items.append(item)
            if len(items) >= max_items:
                break
        if items:
            return items
    return []


# ----------------------------------------------------------------------------- clasificacion

def _to_usd(amount: float, currency: str | None, cfg: dict) -> tuple[float | None, str]:
    cur = (currency or "").strip().upper()
    if not cur:
        return None, "moneda desconocida"
    if cur in _USD:
        return float(amount), ""
    usd = to_usd(amount, cur, cfg)
    if usd is None:
        return None, f"precio en {cur} sin tasa en fx.rates"
    return usd, ""


def classify(evidence: dict, cfg: dict) -> dict[str, Any]:
    score, reasons = 0.0, []
    plat = evidence.get("checkout_platform")
    if plat:
        score += 0.5
        reasons.append(f"checkout de plataforma conocida ({plat}) +0.5")
    if evidence.get("format"):
        score += 0.15
        reasons.append(f"palabra de formato ({evidence['format']}) +0.15")
    billing = str(evidence.get("billing") or "").lower()
    amount = evidence.get("price_amount")
    if billing in _RECURRING:
        score -= 0.5
        reasons.append(f"cobro recurrente ({billing}) -0.5")
    elif amount is not None:
        usd, why = _to_usd(amount, evidence.get("price_currency"), cfg)
        cap = float(val(cfg, "detect.low_ticket_max_usd", 47))
        if usd is None:
            reasons.append(f"ticket bajo no evaluado: {why}")
        elif usd <= cap:
            score += 0.15
            reasons.append(f"pago unico de {usd:.2f} USD (tope {cap:g}) +0.15")
        else:
            reasons.append(f"precio {usd:.2f} USD sobre el tope de ticket bajo ({cap:g})")
    gd = evidence.get("guarantee_days")
    if gd:
        score += 0.1
        reasons.append(f"garantia de {gd} dias +0.1")
    syl = evidence.get("syllabus") or []
    if len(syl) >= 3:
        score += 0.1
        reasons.append(f"temario publico de {len(syl)} items +0.1")
    conf = round(max(0.0, min(1.0, score)), 2)
    return {"is_infoproduct": conf >= float(val(cfg, "detect.min_confidence", 0.5)), "confidence": conf, "reasons": reasons}


# ----------------------------------------------------------------------------- deteccion por nicho

def _detect_format(texts: list[str], cfg: dict) -> str | None:
    blob = " ".join(t for t in texts if t).casefold()
    best, best_n = None, 0
    for key, kws in (val(cfg, "detect.format_keywords", {}) or {}).items():
        n = sum(len(re.findall(rf"(?<!\w){re.escape(str(k).casefold())}(?:s|es)?(?!\w)", blob)) for k in kws)
        if n > best_n:
            best, best_n = key, n
    return best


def _read_html(html_path: str | None, data_dir: Path) -> str | None:
    if not html_path:
        return None
    for base in (Path(data_dir), REPO_ROOT):
        p = Path(html_path) if Path(html_path).is_absolute() else base / html_path
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    return None


def _strip_query(url: str) -> str:
    try:
        p = urlsplit(url)
    except ValueError:
        return url
    return f"{p.scheme}://{p.netloc}{p.path}" if p.scheme else url.split("?")[0].split("#")[0]


def _label(signals: dict, cfg: dict) -> str:
    days = signals["max_days_active"]
    if days >= int(val(cfg, "detect.persistent_days", 60)):
        return "persistente"
    if (days >= int(val(cfg, "detect.candidate_min_days", 30))
            and signals["max_copy_variants"] >= int(val(cfg, "detect.candidate_min_copies", 3))):
        return "candidato"
    return "debil"


def _signals(ads: list[sqlite3.Row], cfg: dict) -> dict[str, Any]:
    s = {"max_days_active": max([a["days_active"] or 0 for a in ads] or [0]),
         "max_copy_variants": max([a["copy_variant_count"] or 0 for a in ads] or [0]),
         "max_duplicates": max([a["duplicate_count"] or 0 for a in ads] or [0]),
         "active_ads": sum(1 for a in ads if a["is_active"])}
    s["label"] = _label(s, cfg)
    return s


def _mode(vals: list[Any]) -> Any:
    vals = [v for v in vals if v]
    return max(set(vals), key=vals.count) if vals else None


def _upsert(conn: sqlite3.Connection, niche: str, key: str, row: dict[str, Any]) -> int:
    ts = now_iso()
    old = conn.execute("SELECT id, status, signals_json FROM info_detected WHERE niche_slug=? AND product_key=?",
                       (niche, key)).fetchone()
    if old is not None and old["status"] == "descartado":
        try:
            disc = (json.loads(old["signals_json"] or "{}") or {}).get("discarded")
        except ValueError:
            disc = None
        sig = json.loads(row["signals_json"])
        if disc:
            sig["discarded"] = disc
        row["signals_json"] = json.dumps(sig, ensure_ascii=False)
    cols = list(row)
    if old is None:
        conn.execute(f"INSERT INTO info_detected(niche_slug, product_key, status, created_at, updated_at, "
                     f"{', '.join(cols)}) VALUES(?,?,?,?,?,{','.join('?' * len(cols))})",
                     [niche, key, "detectado", ts, ts] + [row[c] for c in cols])
        return int(conn.execute("SELECT id FROM info_detected WHERE niche_slug=? AND product_key=?",
                                (niche, key)).fetchone()["id"])
    conn.execute(f"UPDATE info_detected SET updated_at=?, {', '.join(c + '=?' for c in cols)} WHERE id=?",
                 [ts] + [row[c] for c in cols] + [old["id"]])
    return int(old["id"])


def _discard(conn: sqlite3.Connection, detected_id: int, by: str, note: str) -> bool:
    r = conn.execute("SELECT signals_json FROM info_detected WHERE id=?", (detected_id,)).fetchone()
    if r is None:
        return False
    try:
        sig = json.loads(r["signals_json"] or "{}") or {}
    except ValueError:
        sig = {}
    sig["discarded"] = {"by": by, "note": note, "at": now_iso()}
    conn.execute("UPDATE info_detected SET status='descartado', signals_json=?, updated_at=? WHERE id=?",
                 (json.dumps(sig, ensure_ascii=False), now_iso(), detected_id))
    conn.commit()
    return True


# ----------------------------------------------------------------------------- huellas en HTML (M1-P2)

_ATTR_RE = re.compile(r"""(?is)<(script|form|iframe)\b[^>]*?\b(?:src|action)\s*=\s*["']([^"']+)["']""")


def html_fingerprint(html: str, cfg: dict) -> tuple[str | None, str, str]:
    """(plataforma, confianza, huella) buscando ``detect.html_fingerprints`` en ``src``/``action`` del HTML crudo."""
    prints = val(cfg, "detect.html_fingerprints", []) or []
    for m in _ATTR_RE.finditer(html or ""):
        target = m.group(2).strip().casefold()
        for item in prints:
            pat = str(item.get("pattern", "")).strip().casefold()
            if pat and pat in target:
                return item.get("platform"), "C", pat
    return None, "", ""


# ----------------------------------------------------------------------------- extraccion con IA (M1-P2)

_NF = "not_found"
_AI_SCALARS = ("format", "promise", "order_bump", "upsell")
_AI_LISTS = ("syllabus", "bonuses")


def _tokens(s: Any) -> list[str]:
    from intel_db import _norm
    return re.findall(r"\w+", _norm(s))


def _empty_extraction(ok: bool = False, provider: str = "none", error: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {k: _NF for k in _AI_SCALARS}
    out.update({k: [] for k in _AI_LISTS})
    out.update({"evidence": {}, "rejected": [], "ok": ok, "provider": provider})
    if error:
        out["error"] = error
    return out


def _quote_problem(quote: Any, page_norm: str) -> str:
    from intel_db import _norm
    q = _norm(quote or "")
    if not q:
        return "sin cita"
    if len(_tokens(q)) < 3:
        return "cita de menos de 3 palabras"
    if q not in page_norm:
        return "la cita no aparece en la página"
    return ""


def ai_extract(page_text: str, ad_texts: list[str], cfg: dict, provider: str) -> dict[str, Any]:
    """Pide a la IA formato, promesa, temario, bump, upsell y bonos con una cita literal por campo. El texto de la
    página y de los anuncios va como dato no confiable. Cada campo se acepta solo si su cita aparece en la página, tiene
    al menos 3 palabras y contiene los tokens del valor; si no, queda ``not_found`` y se anota en ``rejected``.
    Sin proveedor (o IA no disponible) no se acepta nada y ``ok`` es False."""
    if not provider or str(provider).lower() == "none":
        return _empty_extraction(False, "none", "IA desactivada (provider=none)")
    try:
        import ai
        import offer_forge
        from intel_db import _norm
    except Exception as exc:  # noqa: BLE001  degradacion declarada
        return _empty_extraction(False, str(provider), f"módulo de IA no disponible: {type(exc).__name__}")
    cap = int(val(cfg, "detect.ai_max_chars", 8000) or 8000)
    ads_block = "\n---\n".join(str(t) for t in (ad_texts or []) if t)[: max(1, cap // 4)]
    keys = ", ".join(sorted((val(cfg, "detect.format_keywords", {}) or {}).keys()))
    prompt = (
        "Eres un analista que lee la página de venta de un producto digital y extrae datos. "
        f"{offer_forge.UNTRUSTED_RULE}\n"
        "Devuelve SOLO un JSON con esta forma: "
        '{"format": str, "promise": str, "syllabus": [str], "order_bump": str, "upsell": str, "bonuses": [str], '
        '"evidence": {"campo": "cita literal copiada de la página, de al menos 3 palabras"}}. '
        f"El campo format debe ser uno de: {keys}. Cada campo con valor necesita su cita literal en evidence. "
        "Si un dato no aparece en la página, déjalo vacío; no inventes.\n\n"
        f"Texto de la página:\n{offer_forge._wrap(str(page_text or '')[:cap])}\n\n"
        f"Textos de los anuncios:\n{offer_forge._wrap(ads_block)}"
    )
    res = ai.run_json(prompt, tier="fast", provider=str(provider))
    out = _empty_extraction(bool(res.get("ok")), str(res.get("provider", provider)))
    data = res.get("data")
    if not res.get("ok") or not isinstance(data, dict):
        out["ok"] = False
        out["error"] = str(res.get("error") or "respuesta de IA sin objeto JSON")
        return out
    page_norm = _norm(page_text or "")
    quotes = data.get("evidence") if isinstance(data.get("evidence"), dict) else {}
    keys_ok = {str(k).casefold() for k in (val(cfg, "detect.format_keywords", {}) or {})}
    for field in _AI_SCALARS + _AI_LISTS:
        raw = data.get(field)
        items = [str(x).strip() for x in raw if str(x).strip()] if isinstance(raw, list) and field in _AI_LISTS else \
            ([str(raw).strip()] if raw not in (None, "", []) and not isinstance(raw, (list, dict)) and field in _AI_SCALARS else [])
        if not items:
            continue
        quote = quotes.get(field)
        why = _quote_problem(quote, page_norm)
        if not why:
            qtok = set(_tokens(quote))
            items = [x for x in items if _tokens(x) and set(_tokens(x)) <= qtok]
            if not items:
                why = "el valor no está en la cita"
        if not why and field == "format":
            items = [x.casefold() for x in items if x.casefold() in keys_ok]
            if not items:
                why = "formato fuera del catálogo"
        if why:
            out["rejected"].append({"field": field, "reason": why, "quote": str(quote or "")[:200]})
            continue
        out[field] = items if field in _AI_LISTS else items[0]
        out["evidence"][field] = str(quote)
    return out


def detect_niche(conn: sqlite3.Connection, niche_slug: str, info_cfg: dict, data_dir: Path,
                 provider: str = "none") -> dict[str, Any]:
    """Arma una ficha por producto (clave: URL de checkout sin query, o la landing canonica). Con ``provider`` distinto
    de ``none`` completa formato, promesa, temario, bump, upsell y bonos con ``ai_extract`` (verificado contra la página);
    precio y garantía siempre vienen de ``observed_offers``."""
    from funnel_spy import parse_page  # import perezoso: funnel_spy es pesado
    from intel_db import canonicalize_url

    conn.row_factory = sqlite3.Row
    comps = conn.execute("SELECT * FROM competitors WHERE niche_slug=? AND COALESCE(relevance,'unknown')!='irrelevant'",
                         (niche_slug,)).fetchall()
    # competidores que pasaron a irrelevantes: sus fichas se descartan
    for r in conn.execute(
            "SELECT d.id FROM info_detected d JOIN competitors c ON c.id=d.competitor_id "
            "WHERE d.niche_slug=? AND c.relevance='irrelevant' AND d.status!='descartado'", (niche_slug,)).fetchall():
        _discard(conn, r["id"], "sistema", "irrelevante")

    units: dict[str, dict[str, Any]] = {}  # product_key -> unidad (dedup entre landings)
    for comp in comps:
        ads = conn.execute("SELECT * FROM ads WHERE niche_slug=? AND competitor_id=?", (niche_slug, comp["id"])).fetchall()
        landings = conn.execute("SELECT * FROM landings WHERE niche_slug=? AND competitor_id=?",
                                (niche_slug, comp["id"])).fetchall()
        used: set[str] = set()
        groups: list[tuple[sqlite3.Row | None, list[sqlite3.Row]]] = []
        for ld in landings:
            lads = [a for a in ads if canonicalize_url(a["link_url"] or "") == ld["canonical_url"]]
            used.update(a["ad_archive_id"] for a in lads)
            groups.append((ld, lads))
        rest = [a for a in ads if a["ad_archive_id"] not in used]
        for a in rest:  # checkout solo en el anuncio (sin landing)
            if checkout_platform(a["link_url"] or "", info_cfg)[0]:
                groups.append((None, [a]))
        for ld, lads in groups:
            snap = offer = None
            html = None
            if ld is not None:
                snap = conn.execute("SELECT * FROM landing_snapshots WHERE landing_id=? ORDER BY id DESC LIMIT 1",
                                    (ld["id"],)).fetchone()
                offer = conn.execute("SELECT * FROM observed_offers WHERE landing_id=? ORDER BY id DESC LIMIT 1",
                                     (ld["id"],)).fetchone()
                html = _read_html(snap["html_path"], data_dir) if snap else None
            page = parse_page(html) if html else None
            ctas = page["ctas"] if page else []
            page_text = page["text"] if page else ((snap["text_excerpt"] if snap else "") or "")
            candidates = [a["link_url"] for a in lads if a["link_url"]] + [c.get("href") for c in ctas if c.get("href")]
            plat, pconf, curl = None, "", None
            for u in candidates:
                p, c = checkout_platform(u, info_cfg)
                if p:
                    plat, pconf, curl = p, c, u
                    break
            if not curl and (ld is None or snap is None):
                continue  # sin checkout y sin captura de la landing no hay nada que fichar
            key = _strip_query(curl) if curl else ld["canonical_url"]
            u = units.setdefault(key, {"comp": comp, "landing": ld, "snap": snap, "offer": offer, "html": html,
                                       "ctas": ctas, "page": page, "text": page_text, "ads": {},
                                       "plat": plat, "pconf": pconf, "curl": curl})
            for a in lads:
                u["ads"][a["ad_archive_id"]] = a
            if u["landing"] is None and ld is not None:
                u.update(landing=ld, snap=snap, offer=offer, html=html, ctas=ctas, page=page, text=page_text)

    ids: list[int] = []
    persistent = infos = 0
    for key, u in units.items():
        ads = list(u["ads"].values())
        offer, comp, ld = u["offer"], u["comp"], u["landing"]
        syl = extract_syllabus(_lined_text(u["html"]), info_cfg) if u["html"] else []
        texts = [x for a in ads for x in (a["title"], a["body"])] + [u["text"]]
        fmt = _detect_format(texts, info_cfg)
        extra_reasons: list[str] = []
        if not u["plat"] and u["html"]:
            fp_plat, fp_conf, fp = html_fingerprint(u["html"], info_cfg)
            if fp_plat:
                u["plat"], u["pconf"] = fp_plat, fp_conf
                extra_reasons.append(f"huella en HTML ({fp}) -> {fp_plat}")
        # extraccion con IA (solo con proveedor y con texto de la pagina contra el que verificar)
        ax: dict[str, Any] | None = None
        ai_note = ""
        if provider and str(provider).lower() != "none":
            if u["text"]:
                ax = ai_extract(u["text"], [x for x in texts[:-1] if x], info_cfg, provider)
                if not ax["ok"]:
                    ai_note = ax.get("error", "IA no disponible")
                    ax = None
            else:
                ai_note = "sin texto de página para verificar"
        if ax and fmt is None and ax["format"] != _NF:
            fmt = ax["format"]
        if ax and not syl and ax["syllabus"]:
            syl = ax["syllabus"]
        ev = {"checkout_platform": u["plat"], "checkout_confidence": u["pconf"], "format": fmt,
              "billing": offer["billing"] if offer else None,
              "price_amount": offer["price_amount"] if offer else None,
              "price_currency": offer["price_currency"] if offer else None,
              "guarantee_days": offer["guarantee_days"] if offer else None, "syllabus": syl}
        cls = classify(ev, info_cfg)
        # todas las ads del anunciante dan las senales de permanencia
        comp_ads = conn.execute("SELECT * FROM ads WHERE niche_slug=? AND competitor_id=?",
                                (niche_slug, comp["id"])).fetchall()
        sig = _signals(comp_ads, info_cfg)
        sig["reasons"] = extra_reasons + cls["reasons"]
        sig["extraction"] = "ai" if ax else "deterministic"
        if ai_note:
            sig["ai_note"] = ai_note
        ai_promise = ax["promise"] if ax and ax["promise"] != _NF else None
        promise = (offer["promise"] if offer and offer["promise"] else None) or ai_promise or (
            (u["page"]["h1"][0] if u["page"] and u["page"]["h1"] else None)) or (ads[0]["title"] if ads else None)
        evidence = offer["evidence_json"] if offer and offer["evidence_json"] else "{}"
        bump = offer["order_bump"] if offer else None
        upsell = offer["upsell"] if offer else None
        bonuses = offer["bonuses_json"] if offer else None
        if ax:
            try:
                ev_obj = json.loads(evidence) or {}
            except ValueError:
                ev_obj = {}
            if not isinstance(ev_obj, dict):
                ev_obj = {}
            ev_obj["ai"] = ax["evidence"]
            ev_obj["rejected"] = ax["rejected"]
            evidence = json.dumps(ev_obj, ensure_ascii=False)
            bump = bump or (ax["order_bump"] if ax["order_bump"] != _NF else None)
            upsell = upsell or (ax["upsell"] if ax["upsell"] != _NF else None)
            if not bonuses and ax["bonuses"]:
                bonuses = json.dumps(ax["bonuses"], ensure_ascii=False)
        niche_row = conn.execute("SELECT language FROM niches WHERE slug=?", (niche_slug,)).fetchone()
        row = {
            "competitor_id": comp["id"], "landing_id": ld["id"] if ld else None,
            "ad_ids_json": json.dumps(sorted(u["ads"]), ensure_ascii=False),
            "source_country": _mode([a["country"] for a in ads]),
            "language": niche_row["language"] if niche_row else None,
            "checkout_platform": u["plat"], "checkout_url": u["curl"],
            "is_infoproduct": 1 if cls["is_infoproduct"] else 0, "infoproduct_confidence": cls["confidence"],
            "format": fmt, "promise": promise,
            "price_amount": offer["price_amount"] if offer else None,
            "price_currency": offer["price_currency"] if offer else None,
            "guarantee_days": offer["guarantee_days"] if offer else None,
            "order_bump": bump, "upsell": upsell, "bonuses_json": bonuses,
            "syllabus_json": json.dumps(syl, ensure_ascii=False), "evidence_json": evidence,
            "signals_json": json.dumps(sig, ensure_ascii=False),
        }
        did = _upsert(conn, niche_slug, key, row)
        ids.append(did)
        if cls["is_infoproduct"]:
            infos += 1
            persistent += 1 if sig["label"] == "persistente" else 0
    conn.commit()
    return {"detected": len(ids), "infoproducts": infos, "persistent": persistent, "ids": ids}


# ----------------------------------------------------------------------------- reporte (M1-P2)

def _json_obj(raw: Any, default: Any) -> Any:
    try:
        v = json.loads(raw) if raw else default
    except (ValueError, TypeError):
        return default
    return v if isinstance(v, type(default)) else default


def _money(amount: Any, currency: Any) -> str:
    return f"{float(amount):.2f} {currency or ''}".strip() if amount is not None else "-"


def _learnings_block(conn: sqlite3.Connection, learnings: Any) -> str:
    """Bloque "Lo que ya se aprendió" de una ficha (vacío si no hay lecciones). Import perezoso con aviso."""
    if not learnings:
        return ""
    try:
        import learnings_feed
    except ImportError:
        return ('<p>Lo que ya se aprendió</p><p class="muted">El módulo learnings_feed no está disponible: no se pueden '
                'mostrar las lecciones aplicadas.</p>')
    return f"<p>Lo que ya se aprendió</p>{learnings_feed.render_html(learnings, conn)}"


def build_report(conn: sqlite3.Connection, niche_slug: str, reports_dir: Path | str | None = None) -> Path:
    """Escribe ``productos-<slug>.html`` con resumen, tabla, temario con evidencia y descartados."""
    from common import esc, kpi_band, render_page, slugify, table, write_report
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT d.*, c.page_name FROM info_detected d LEFT JOIN competitors c ON c.id=d.competitor_id "
                        "WHERE d.niche_slug=? ORDER BY d.id", (niche_slug,)).fetchall()
    live = [r for r in rows if r["status"] != "descartado"]
    gone = [r for r in rows if r["status"] == "descartado"]
    infos = [r for r in live if r["is_infoproduct"]]

    def sig(r: sqlite3.Row) -> dict[str, Any]:
        return _json_obj(r["signals_json"], {})

    persistent = sum(1 for r in infos if sig(r).get("label") == "persistente")
    summary = kpi_band([
        {"label": "Fichas activas", "value": len(live)},
        {"label": "Infoproductos", "value": len(infos), "tone": "teal"},
        {"label": "Persistentes", "value": persistent, "tone": "accent"},
        {"label": "Descartadas", "value": len(gone)},
    ])
    trs = []
    for r in live:
        s = sig(r)
        trs.append([r["page_name"] or "-", r["checkout_platform"] or "sin plataforma", r["format"] or "-",
                    _money(r["price_amount"], r["price_currency"]),
                    f"{r['guarantee_days']} días" if r["guarantee_days"] else "-", r["order_bump"] or "-",
                    f"{s.get('label', '-')} ({s.get('max_days_active', 0)} d, {s.get('max_copy_variants', 0)} copias, "
                    f"{s.get('active_ads', 0)} activos)",
                    f"{(r['infoproduct_confidence'] or 0):.2f}" + (" · infoproducto" if r["is_infoproduct"] else " · no"),
                    "; ".join(s.get("reasons", []))])
    t_table = table(["Anunciante", "Plataforma", "Formato", "Precio", "Garantía", "Bump", "Señales", "Confianza", "Motivos"],
                    trs)
    blocks = []
    for r in live:
        syl = _json_obj(r["syllabus_json"], [])
        ev = _json_obj(r["evidence_json"], {})
        quotes = []
        for k, v in ev.items():
            if isinstance(v, dict) and v.get("quote"):
                quotes.append(f"{k}: «{v['quote']}»")
            elif k == "ai" and isinstance(v, dict):
                quotes += [f"IA · {f}: «{q}»" for f, q in v.items()]
            elif k == "rejected" and isinstance(v, list):
                quotes += [f"Rechazado · {x.get('field')}: {x.get('reason')}" for x in v if isinstance(x, dict)]
        li = "".join(f"<li>{esc(x)}</li>" for x in syl) or '<li class="muted">Sin temario público.</li>'
        ql = "".join(f"<li>{esc(x)}</li>" for x in quotes) or '<li class="muted">Sin evidencia citada.</li>'
        blocks.append(f"<h3>{esc(r['page_name'] or r['product_key'])}</h3><p>{esc(r['promise'] or '-')}</p>"
                      f"<p class=\"muted\">Extracción: {esc(sig(r).get('extraction', '-'))}</p>"
                      f"<ul>{li}</ul><p>Evidencia</p><ul>{ql}</ul>{_learnings_block(conn, sig(r).get('learnings'))}")
    drows = [[r["page_name"] or r["product_key"], (sig(r).get("discarded") or {}).get("by", "-"),
              (sig(r).get("discarded") or {}).get("note", "-")] for r in gone]
    html = render_page(
        f"Productos detectados · {niche_slug}", "Detectar",
        "Fichas de productos digitales de compra directa con su evidencia citada.",
        [{"num": "01", "title": "Resumen", "html": summary},
         {"num": "02", "title": "Productos", "html": t_table},
         {"num": "03", "title": "Temario y evidencia", "html": "".join(blocks) or '<p class="muted">Sin fichas.</p>'},
         {"num": "04", "title": "Descartados y motivos", "html": table(["Producto", "Por", "Motivo"], drows)}])
    return write_report(f"productos-{slugify(niche_slug)}", html, reports_dir)


# ----------------------------------------------------------------------------- etapa

def run_stage(ctx: Any) -> dict[str, Any]:
    conn = ctx.conn
    n = conn.execute("SELECT COUNT(*) FROM landing_snapshots s JOIN landings l ON l.id=s.landing_id WHERE l.niche_slug=?",
                     (ctx.slug,)).fetchone()[0]
    if not n:
        return {"status": "skipped", "summary": "sin landings capturadas", "data": {}}
    cfg = getattr(ctx, "info_cfg", None) or load_info_config()
    res = detect_niche(conn, ctx.slug, cfg, Path(ctx.ddir), ctx.provider())
    try:  # aprendizajes previos (M9-P3): solo informan en signals_json.learnings; si falla se declara
        from learnings_feed import annotate_detected  # import perezoso
        res["learnings_applied"] = annotate_detected(conn, ctx.slug, cfg)
    except Exception as exc:  # noqa: BLE001  no tumba la etapa
        res["learnings_warning"] = f"aprendizajes no aplicados: {type(exc).__name__}: {exc}"[:200]
    rdir = getattr(ctx, "reports_dir", None)
    if rdir is not None:
        try:
            res["report"] = str(build_report(conn, ctx.slug, rdir))
        except Exception as exc:  # noqa: BLE001  el reporte no tumba la etapa; se declara
            res["report_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return {"status": "ok",
            "summary": f"{res['detected']} fichas, {res['infoproducts']} infoproductos ({res['persistent']} persistentes)",
            "data": res}


# ----------------------------------------------------------------------------- CLI

def _list(conn: sqlite3.Connection, niche: str) -> None:
    for r in conn.execute("SELECT * FROM info_detected WHERE niche_slug=? ORDER BY id", (niche,)):
        try:
            label = (json.loads(r["signals_json"] or "{}") or {}).get("label", "")
        except ValueError:
            label = ""
        print(f"{r['id']:>3} | {r['status']:<10} | info={r['is_infoproduct']} {r['infoproduct_confidence']} | "
              f"{r['checkout_platform'] or '-':<10} | {r['format'] or '-':<10} | "
              f"{r['price_amount'] if r['price_amount'] is not None else '-'} {r['price_currency'] or ''} | {label} | "
              f"{r['product_key']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Detecta infoproductos de compra directa en intel.db")
    ap.add_argument("--niche", required=True)
    ap.add_argument("--db")
    ap.add_argument("--data-dir")
    ap.add_argument("--provider", default="none")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--report", action="store_true", help="escribe reportes/productos-<slug>.html")
    ap.add_argument("--reports-dir")
    ap.add_argument("--discard", type=int, metavar="ID")
    ap.add_argument("--by", default="")
    ap.add_argument("--note", default="")
    a = ap.parse_args(argv)
    from intel_db import connect
    conn = connect(a.db)
    try:
        if a.discard is not None:
            if not a.by:
                print("--discard requiere --by NOMBRE", file=sys.stderr)
                return 2
            ok = _discard(conn, a.discard, a.by, a.note)
            print(f"ficha {a.discard} descartada" if ok else f"ficha {a.discard} no existe")
            return 0 if ok else 1
        if a.list:
            _list(conn, a.niche)
            return 0
        from common import data_dir as _dd
        ddir = Path(a.data_dir) if a.data_dir else _dd(a.niche)
        res = detect_niche(conn, a.niche, load_info_config(), ddir, a.provider)
        print(f"{res['detected']} fichas, {res['infoproducts']} infoproductos ({res['persistent']} persistentes)")
        if a.report:
            print(f"reporte: {build_report(conn, a.niche, a.reports_dir)}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
