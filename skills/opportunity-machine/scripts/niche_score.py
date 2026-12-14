#!/usr/bin/env python3
"""Score de nicho v0 (0-100) de Build 08. HEURISTICA SIN CALIBRAR.

Score aditivo y auditable con seis componentes (spec seccion 6): demand, scaling, headroom, pain,
offer_gap, confidence. Pesos de ``cfg["score_weights"]`` (se reescalan a 100 si no suman 100, asi el
total nunca supera 100). Cada componente devuelve ``{points, max, raw, explanation, no_data}``.
Componentes sin datos valen 0, llevan ``no_data: true`` y bajan ``confidence``. Nunca se imputa.

API:
    score_niche(conn, niche_slug, cfg, save=True) -> dict
    rank_niches(conn, cfg) -> list[dict]          ultimo score de cada nicho, mejor primero
    persistent_advertisers(conn, slug, cfg) -> list[dict]
    detect_language(text) -> "es"|"en"|"pt"|None
CLI:
    python niche_score.py --niche <slug> [--db PATH]
    python niche_score.py --all [--db PATH] [--reports-dir DIR]     (escribe ranking-nichos.html)

Decisiones documentadas:
  * demand = anunciantes unicos con >=1 anuncio de >= persistent_days; lineal hasta 8 y tope (satura).
    El volumen de anuncios de un mismo anunciante NO suma: eso es concentracion, no demanda.
  * scaling: persistente "escala" si algun anuncio suyo tiene copy_variant_count>=3 o duplicate_count>=3,
    o tiene >=3 anuncios activos a la vez ("varios").
  * headroom = 1 - cuota de anuncios activos del top 3 de anunciantes. Con menos de 4 anunciantes con
    anuncios activos el top 3 abarca (casi) todo el mercado por construccion: valor no informativo,
    se marca no_data (no se imputa 0 ni 1).
  * pain: evidencias DISTINTAS = pains con cita + citas de objeciones, texto normalizado (intel_db._norm), sin
    repetir y con >= pain_min_words (6) palabras; satura en 10. Gate: >= pain_gate_min (3) evidencias distintas
    (1-2 = no_cumplido, 0 = sin_datos).
  * offer_gap: media de las sub-senales disponibles (dispersion de precios [CV/0.5, necesita >=2
    precios], proporcion sin garantia, brecha de idioma; media simple = 1/3 c/u). 'Sin precio visible' NO puntua y las
    ofertas sin precio ni garantia extraidos se ignoran: una extraccion fallida no suma). Sin
    observed_offers solo queda el idioma; si tampoco hay idioma comparable -> no_data.
  * confidence: 0.35 cobertura de landings con precio o garantia efectivamente extraidos, 0.25 data_quality utilizable (ok + not_applicable;
    solo 'missing'/vacio penaliza: 'not_applicable' = anuncio que no alcanzo la UE, no hay reach que capturar), 0.25 tamano de
    muestra (anuncios/20), 0.15 historial de snapshots; luego se multiplica por la fraccion de los otros
    5 componentes que tienen datos.
  * ATACAR exige ademas confidence.points/max >= min_confidence_ratio_attack (0.5); si no, INVESTIGAR con
    ``blocked_by_confidence: true`` y el motivo nombra que falta para subir la confianza.
  * Gates: min_persistent_competitors (cumplido / no_cumplido / sin_datos si no hay anuncios) y al menos
    una evidencia de dolor u objecion (cumplido / sin_datos: cero evidencia = no se busco o no hay).
    Mejor caso: ``best_case_total`` = total + maximos de los componentes sin datos; DESCARTAR solo si tambien
    ``best_case_total < score_investigate`` (si no, INVESTIGAR con insufficient_data y el comando que falta).
    Veredicto: ATACAR = todos los gates cumplidos y total >= score_attack; DESCARTAR = total < score_investigate
    con al menos un anuncio ingestado; INVESTIGAR = todo lo demas (un gate no cumplido impide ATACAR, no fuerza
    DESCARTAR). ``insufficient_data`` = sin anuncios o algun gate sin_datos; ``verdict_reason`` explica la decision.
  * Relevancia (relevance.py): si el nicho fue clasificado (algun anunciante != unknown), demand, scaling, headroom,
    el idioma de offer_gap y sus ofertas observadas usan SOLO anunciantes 'relevant'. Excepcion: en demand (y en
    el gate de persistentes) los 'unknown' cuentan a la MITAD: ni se inflan (contarlos enteros) ni se descartan sin
    evidencia; en scaling/headroom/offer_gap quedan fuera (son razones, la mitad no tiene sentido). Nicho sin
    clasificar -> todo cuenta como antes, ``relevance_filtered: false`` y la explicacion lo avisa. ``confidence``
    se multiplica por 1 - 0.4 * (fraccion de anunciantes 'unknown'): sin clasificar vale 0.6x.
  * price_dispersion: CV por moneda (price_currency), solo grupos con >=2 precios, media ponderada por n; sin
    grupos -> sub-senal ausente. ``destinations`` (informativo, no puntua): web propia / whatsapp / redes / sin destino
    de los persistentes contados.
Claves de config opcionales leidas con cfg.get: demand_saturation_n (8), scaling_min_variants (3),
scaling_min_active_ads (3), pain_saturation_n (10), pain_min_words (6), pain_gate_min (3), headroom_min_advertisers (4), price_cv_full (0.5),
sample_full_ads (20).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import intel_db  # noqa: E402

COMPONENTS = ["demand", "scaling", "headroom", "pain", "offer_gap", "confidence"]

_ES = set("el la los las una tu tus con por para que del al muy también como sin está es y en lo se su sus más".split())
_PT = set("os as uma você voce não nao com para seu sua dos das são sao também tambem muito sem está mais como em do da é e um que".split())
_EN = set("the and of to in for is your you with that are on it be this from can not we our how".split())
_STOP = {"es": _ES, "pt": _PT, "en": _EN}
# marcadores casi exclusivos para desempatar palabras compartidas (de, que, e, para, con...)
_UNIQUE = {
    "es": set("el los las una tu tus del muy también está sin y".split()),
    "pt": set("os uma você voce não nao dos das são sao também tambem muito seu sua é".split()),
    "en": _EN,
}


def detect_language(text: str) -> str | None:
    """Heuristica simple de stopwords es/en/pt. None si hay pocas senales o empate."""
    words = re.findall(r"[a-záéíóúñãõçâêôà]+", (text or "").lower())
    if len(words) < 4:
        return None
    scores: dict[str, float] = {}
    for lang, sw in _STOP.items():
        scores[lang] = sum(1 for w in words if w in sw) + sum(1 for w in words if w in _UNIQUE[lang])
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, bs), (_, second) = ranked[0], ranked[1]
    if bs < 2 or bs < second * 1.2:
        return None
    return best


def _weights(cfg: dict[str, Any]) -> dict[str, float]:
    w = {k: float(cfg.get("score_weights", {}).get(k, 0) or 0) for k in COMPONENTS}
    tot = sum(w.values())
    if tot <= 0:
        w = {k: common.DEFAULT_CONFIG["score_weights"][k] for k in COMPONENTS}
        tot = 100.0
    return {k: v * 100.0 / tot for k, v in w.items()}


def _comp(points: float, mx: float, raw: Any, explanation: str, no_data: bool = False) -> dict[str, Any]:
    pts = 0.0 if no_data else max(0.0, min(float(points), mx))
    return {"points": round(pts, 2), "max": round(mx, 2), "raw": raw, "explanation": explanation, "no_data": no_data}


# --------------------------------------------------------------------------- datos

def _ads(conn: sqlite3.Connection, slug: str) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT a.*, c.page_name, c.relevance, c.relevance_role, c.relevance_reason
           FROM ads a LEFT JOIN competitors c ON c.id=a.competitor_id
           WHERE a.niche_slug=?""", (slug,)).fetchall()


def _rel(v: Any) -> str:
    return v if v in ("relevant", "irrelevant") else "unknown"


def _adv_key(r: Any) -> Any:
    return r["competitor_id"] if r["competitor_id"] is not None else r["page_name"]


def _relevance_ctx(ads: list) -> dict[str, Any]:
    """Relevancia por anunciante con anuncios. filtered = el nicho fue clasificado (algun != unknown)."""
    by: dict[Any, tuple[str, str]] = {}
    for r in ads:
        by[_adv_key(r)] = (_rel(r["relevance"]), r["page_name"] or "(sin nombre)")
    cnt = {"relevant": 0, "irrelevant": 0, "unknown": 0}
    for v, _ in by.values():
        cnt[v] += 1
    return {"filtered": any(v != "unknown" for v, _ in by.values()), "counts": cnt,
            "excluded": sorted(n for v, n in by.values() if v == "irrelevant"), "total": len(by)}


def persistent_advertisers(conn: sqlite3.Connection, slug: str, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Anunciantes con >=1 anuncio de days_active >= persistent_days, mas longevo primero."""
    pdays = int(cfg.get("persistent_days", 60))
    vmin = int(cfg.get("scaling_min_variants", 3))
    amin = int(cfg.get("scaling_min_active_ads", 3))
    by: dict[Any, list[sqlite3.Row]] = {}
    for r in _ads(conn, slug):
        by.setdefault(r["competitor_id"] if r["competitor_id"] is not None else r["page_name"], []).append(r)
    out = []
    for rows in by.values():
        if not any((r["days_active"] or 0) >= pdays for r in rows):
            continue
        top = max(rows, key=lambda r: r["days_active"] or 0)
        active = sum(1 for r in rows if r["is_active"])
        scales = (any((r["copy_variant_count"] or 0) >= vmin or (r["duplicate_count"] or 0) >= vmin for r in rows)
                  or active >= amin)
        out.append({
            "competitor_id": top["competitor_id"], "page_name": top["page_name"] or "(sin nombre)",
            "ads": len(rows), "active_ads": active, "top_ad_id": top["ad_archive_id"],
            "top_days": top["days_active"] or 0, "top_variants": top["copy_variant_count"] or 1,
            "top_duplicates": top["duplicate_count"] or 1, "top_title": top["title"] or "",
            "link_url": top["link_url"] or "", "landing_domain": top["landing_domain"] or "",
            "relevance": _rel(top["relevance"]), "relevance_role": top["relevance_role"] or "",
            "relevance_reason": top["relevance_reason"] or "",
            "ad_library_url": f"https://www.facebook.com/ads/library/?id={top['ad_archive_id']}",
            "scales": bool(scales),
            "language": detect_language(" ".join((r["body"] or "") for r in rows)),
        })
    out.sort(key=lambda d: d["top_days"], reverse=True)
    return out


def _latest_offers(conn: sqlite3.Connection, slug: str) -> list[sqlite3.Row]:
    """Una oferta por landing: la del snapshot mas reciente."""
    return conn.execute(
        """SELECT o.*, c.relevance FROM observed_offers o JOIN landings l ON l.id=o.landing_id
           LEFT JOIN competitors c ON c.id=l.competitor_id
           WHERE l.niche_slug=? AND o.id=(SELECT MAX(o2.id) FROM observed_offers o2 WHERE o2.landing_id=o.landing_id)""",
        (slug,)).fetchall()


def _pain_count(conn: sqlite3.Connection, slug: str, cfg: dict[str, Any] | None = None) -> tuple[int, int]:
    """Dolores DISTINTOS: texto normalizado (intel_db._norm), >= pain_min_words palabras, sin repetir entre
    pains y citas de objeciones. Diez filas iguales o un titulo de una palabra cuentan 1 y 0."""
    minw = int((cfg or {}).get("pain_min_words", 6))
    seen: set[str] = set()

    def _take(text: Any) -> bool:
        if not isinstance(text, str):
            return False
        t = intel_db._norm(text)
        if len(t.split()) < minw or t in seen:
            return False
        seen.add(t)
        return True

    pains = sum(1 for r in conn.execute("SELECT quote FROM pains WHERE niche_slug=?", (slug,)) if _take(r["quote"]))
    obj = 0
    for r in conn.execute("SELECT quotes_json FROM objections WHERE niche_slug=?", (slug,)):
        try:
            qs = json.loads(r["quotes_json"] or "[]")
        except ValueError:
            qs = []
        for q in qs:
            t = q.get("text") if isinstance(q, dict) else q
            if _take(t):
                obj += 1
    return pains, obj


# --------------------------------------------------------------------------- componentes

def _num(x: float) -> Any:
    return int(x) if float(x).is_integer() else round(x, 1)


def _c_demand(ads: list, n_eff: float, rc: dict[str, Any], wmax: float, cfg: dict[str, Any]) -> dict[str, Any]:
    if not ads:
        return _comp(0, wmax, None, "Sin anuncios ingestados.", True)
    sat = float(cfg.get("demand_saturation_n", 8))
    pts = wmax * min(n_eff, sat) / sat
    pdays = cfg.get("persistent_days", 60)
    raw: dict[str, Any] = {"persistent_advertisers": _num(n_eff), "ads_total": len(ads), "saturation_n": sat}
    if rc["filtered"]:
        raw.update({"persistent_relevant": rc["pers_relevant"], "persistent_unknown": rc["pers_unknown"],
                    "excluded_advertisers": len(rc["excluded"])})
        txt = (f"{rc['pers_relevant']} anunciantes relevantes con algun anuncio de {pdays}+ dias"
               + (f" + {rc['pers_unknown']} sin clasificar contados a la mitad (ni inflar ni descartar sin evidencia)" if rc["pers_unknown"] else "")
               + f" = {n_eff:g} (satura en {sat:g}); {len(rc['excluded'])} anunciantes excluidos por irrelevantes; "
               f"{len(ads)} anuncios en total no suman demanda.")
    else:
        txt = (f"{n_eff:g} anunciantes unicos con algun anuncio de {pdays}+ dias (satura en {sat:g}); "
               f"{len(ads)} anuncios en total no suman demanda. Sin filtro de relevancia (nicho sin clasificar: python relevance.py --niche ...).")
    return _comp(pts, wmax, raw, txt)


def _excl_note(rc: dict[str, Any] | None) -> str:
    if not rc:
        return ""
    if not rc["filtered"]:
        return " Sin filtro de relevancia."
    return f" Excluidos {len(rc['excluded'])} irrelevantes y {rc['counts']['unknown']} sin clasificar."


def _c_scaling(pers: list, ads: list, wmax: float, rc: dict[str, Any] | None = None) -> dict[str, Any]:
    if not ads:
        return _comp(0, wmax, None, "Sin anuncios ingestados.", True)
    if not pers:
        return _comp(0, wmax, {"scaling": 0, "persistent": 0}, "Sin anunciantes persistentes: no hay a quien medir escalado.")
    k = sum(1 for p in pers if p["scales"])
    return _comp(wmax * k / len(pers), wmax, {"scaling": k, "persistent": len(pers)},
                 f"{k} de {len(pers)} persistentes con senales de escalado (variantes/duplicados >=3 o varios anuncios activos)."
                 + _excl_note(rc))


def _c_headroom(ads: list, wmax: float, cfg: dict[str, Any], rc: dict[str, Any] | None = None) -> dict[str, Any]:
    active = [r for r in ads if r["is_active"]]
    counts: dict[Any, int] = {}
    for r in active:
        k = r["competitor_id"] if r["competitor_id"] is not None else r["page_name"]
        counts[k] = counts.get(k, 0) + 1
    minadv = int(cfg.get("headroom_min_advertisers", 4))
    if not active:
        return _comp(0, wmax, None, "Sin anuncios activos para medir concentracion.", True)
    if len(counts) < minadv:
        return _comp(0, wmax, {"advertisers_with_active": len(counts)},
                     f"Solo {len(counts)} anunciante(s) con anuncios activos (<{minadv}): la cuota del top 3 no es informativa." + _excl_note(rc), True)
    top3 = sum(sorted(counts.values(), reverse=True)[:3])
    share = top3 / len(active)
    return _comp(wmax * (1 - share), wmax, {"top3_share": round(share, 3), "active_ads": len(active)},
                 f"El top 3 concentra {share:.0%} de {len(active)} anuncios activos; margen {1 - share:.0%}." + _excl_note(rc))


def _c_pain(pains: int, obj: int, wmax: float, cfg: dict[str, Any]) -> dict[str, Any]:
    n = pains + obj
    if n == 0:
        return _comp(0, wmax, None, "Sin dolores ni objeciones con cita.", True)
    sat = float(cfg.get("pain_saturation_n", 10))
    return _comp(wmax * min(n, sat) / sat, wmax, {"pains": pains, "objection_quotes": obj, "saturation_n": sat},
                 f"{pains} dolores y {obj} citas de objeciones, distintas y de >= {int(cfg.get('pain_min_words', 6))} palabras "
                 f"({n} evidencias; satura en {sat:g}).")


def _offer_extracted(o: Any) -> bool:
    """Oferta con precio o garantia efectivamente extraidos ('not_found'/vacio = extraccion fallida)."""
    g = (o["guarantee_type"] or "").strip().lower()
    return o["price_amount"] is not None or (g != "" and g != "not_found")


def _price_dispersion(offers: list, cfg: dict[str, Any]) -> tuple[float, str] | None:
    """CV por moneda (precios >0), solo grupos con >=2 precios; media ponderada por n. None si no hay grupo."""
    groups: dict[str, list[float]] = {}
    for o in offers:
        if o["price_amount"] is not None and o["price_amount"] > 0:
            groups.setdefault((o["price_currency"] or "").strip().upper(), []).append(o["price_amount"])
    full = float(cfg.get("price_cv_full", 0.5))
    num = den = 0.0
    parts = []
    for cur, ps in sorted(groups.items()):
        if len(ps) < 2:
            continue
        cv = statistics.pstdev(ps) / statistics.mean(ps)
        num += cv * len(ps)
        den += len(ps)
        parts.append(f"{cur or 'sin moneda'} CV {cv:.2f} ({len(ps)})")
    if not den:
        return None
    return min(1.0, (num / den) / full), "dispersion de precios por moneda: " + ", ".join(parts)


def _c_offer_gap(offers: list, pers: list, niche_lang: str, wmax: float, cfg: dict[str, Any],
                 rc: dict[str, Any] | None = None, offers_excluded: int = 0) -> dict[str, Any]:
    subs: dict[str, float] = {}
    notes: list[str] = []
    if offers:
        pdisp = _price_dispersion(offers, cfg)
        if pdisp:
            subs["price_dispersion"] = pdisp[0]
            notes.append(pdisp[1])
        # Una extraccion fallida (sin precio ni garantia efectivos) no es senal: se excluye en vez de premiarla.
        # 'sin precio visible' ya no es sub-senal. Peso: media simple de las sub-senales disponibles
        # (price_dispersion, no_guarantee, language_gap = 1/3 c/u; antes 1/4 con no_price).
        eff = [o for o in offers if _offer_extracted(o)]
        if eff:
            noguar = sum(1 for o in eff if not (o["guarantee_type"] or "").strip() or (o["guarantee_type"] or "").lower() in ("none", "not_found", "ninguna"))
            subs["no_guarantee"] = noguar / len(eff)
            notes.append(f"{noguar}/{len(eff)} sin garantia (de {len(offers)} ofertas, {len(offers) - len(eff)} sin extraccion efectiva ignoradas)")
    langs = [p["language"] for p in pers if p["language"]]
    if niche_lang and langs:
        other = sum(1 for lg in langs if lg != niche_lang)
        gap = other > len(langs) / 2
        subs["language_gap"] = 1.0 if gap else 0.0
        notes.append(f"idioma: {other}/{len(langs)} persistentes anuncian en idioma distinto de '{niche_lang}'"
                     + (" (brecha)" if gap else ""))
    if not subs:
        return _comp(0, wmax, None, "Sin ofertas observadas ni idioma comparable (falta funnel_spy o niches.language)." + _excl_note(rc), True)
    frac = sum(subs.values()) / len(subs)
    return _comp(wmax * frac, wmax, {k: round(v, 3) for k, v in subs.items()},
                 f"Media de {len(subs)} sub-senales: " + "; ".join(notes) + "." + _excl_note(rc)
                 + (f" {offers_excluded} ofertas de anunciantes no relevantes fuera." if offers_excluded else ""))


def _c_confidence(conn: sqlite3.Connection, slug: str, ads: list, others: dict[str, dict], wmax: float, cfg: dict[str, Any],
                  rc: dict[str, Any] | None = None) -> dict[str, Any]:
    if not ads:
        return _comp(0, wmax, None, "Sin anuncios: no hay muestra.", True)
    landings = conn.execute("SELECT COUNT(*) FROM landings WHERE niche_slug=?", (slug,)).fetchone()[0]
    with_offer = conn.execute(
        """SELECT COUNT(DISTINCT l.id) FROM landings l JOIN observed_offers o ON o.landing_id=l.id
           WHERE l.niche_slug=? AND (o.price_amount IS NOT NULL
                 OR (TRIM(COALESCE(o.guarantee_type,''))<>'' AND LOWER(TRIM(o.guarantee_type))<>'not_found'))""", (slug,)).fetchone()[0]
    cov = with_offer / landings if landings else 0.0
    # 'not_applicable' (anuncio fuera de la UE: no hay dato de reach) no es un defecto de calidad: solo 'missing'/vacio penaliza.
    dq_strict = sum(1 for r in ads if (r["data_quality"] or "") == "ok") / len(ads)
    dq = sum(1 for r in ads if (r["data_quality"] or "") in ("ok", "not_applicable")) / len(ads)
    sample = min(1.0, len(ads) / float(cfg.get("sample_full_ads", 20)))
    hist = conn.execute(
        """SELECT COUNT(*) FROM (SELECT l.id FROM landings l JOIN landing_snapshots s ON s.landing_id=l.id
           WHERE l.niche_slug=? GROUP BY l.id HAVING COUNT(*)>=2)""", (slug,)).fetchone()[0]
    hist_f = 1.0 if hist else 0.0
    base = 0.35 * cov + 0.25 * dq + 0.25 * sample + 0.15 * hist_f
    with_data = sum(1 for c in others.values() if not c["no_data"])
    frac_data = with_data / len(others)
    unk_share = (rc["counts"]["unknown"] / rc["total"]) if rc and rc["total"] else 0.0
    rel_factor = 1.0 - 0.4 * unk_share
    frac = base * frac_data * rel_factor
    return _comp(wmax * frac, wmax,
                 {"landing_coverage": round(cov, 3), "data_quality_usable": round(dq, 3), "data_quality_ok": round(dq_strict, 3), "sample": round(sample, 3),
                  "has_snapshot_history": bool(hist), "components_with_data": f"{with_data}/{len(others)}",
                  "relevance_factor": round(rel_factor, 3)},
                 f"Landings con oferta {with_offer}/{landings}; data_quality utilizable {dq:.0%} (ok + not_applicable; estrictamente ok {dq_strict:.0%}); muestra {len(ads)} anuncios; "
                 f"historial {'si' if hist else 'no'}; {with_data}/{len(others)} componentes con datos; "
                 + (f"{unk_share:.0%} de anunciantes sin clasificar por relevancia (confianza x{rel_factor:.2f})." if unk_share else "relevancia clasificada."))


_WA = ("wa.me", "whatsapp.com", "wa.link")
_SOCIAL = ("facebook.com", "fb.com", "fb.me", "fb.watch", "instagram.com", "tiktok.com", "linkedin.com", "youtube.com",
           "youtu.be", "twitter.com", "x.com", "t.me", "telegram.me", "m.me", "messenger.com", "linktr.ee", "threads.net")


def _dest_kind(domain: str, url: str) -> str:
    d = (domain or "").strip().lower()
    if not d and url:
        m = re.match(r"^(?:[a-z][a-z0-9+.-]*://)?([^/?#:]+)", url.strip().lower())
        d = m.group(1) if m else ""
    d = d[4:] if d.startswith("www.") else d
    if not d:
        return "sin_destino"
    if any(d == x or d.endswith("." + x) for x in _WA):
        return "whatsapp"
    if any(d == x or d.endswith("." + x) for x in _SOCIAL):
        return "redes_sociales"
    return "web_propia"


def _destinations(pers: list, filtered: bool) -> dict[str, Any]:
    out = {"web_propia": 0, "whatsapp": 0, "redes_sociales": 0, "sin_destino": 0}
    for p in pers:
        out[_dest_kind(p.get("landing_domain", ""), p.get("link_url", ""))] += 1
    out["total"] = len(pers)
    out["basis"] = "persistentes relevantes" if filtered else "persistentes (sin filtro de relevancia)"
    return out


# --------------------------------------------------------------------------- score

def _confidence_gaps(conf: dict[str, Any]) -> str:
    """Que falta para subir la confianza: sub-senales mas bajas."""
    raw = conf.get("raw")
    if not isinstance(raw, dict):
        return "Faltan anuncios ingestados."
    labels = {"landing_coverage": "landings sin oferta extraida (correr funnel_spy.py)",
              "data_quality_usable": "anuncios con data_quality missing o vacio",
              "sample": "muestra pequena de anuncios",
              "has_snapshot_history": "sin historial de snapshots (re-ejecutar funnel_spy.py mas tarde)"}
    raw = {**raw}
    if "data_quality_usable" not in raw:  # registros guardados antes de la revision 2026-12-14
        raw["data_quality_usable"] = raw.get("data_quality_ok", 0)
    vals = {k: (1.0 if raw.get(k) is True else 0.0 if raw.get(k) is False else float(raw.get(k, 0))) for k in labels}
    low = sorted((k for k in labels if vals[k] < 0.5), key=lambda k: vals[k])
    if not low:
        return "Para subir la confianza faltan componentes con datos (dolores, ofertas, idioma)."
    return "Para subir la confianza: " + "; ".join(f"{labels[k]} ({vals[k]:.0%})" if k != "has_snapshot_history" else labels[k] for k in low) + "."


def score_niche(conn: sqlite3.Connection, niche_slug: str, cfg: dict[str, Any], save: bool = True) -> dict[str, Any]:
    w = _weights(cfg)
    ads = _ads(conn, niche_slug)
    pers_all = persistent_advertisers(conn, niche_slug, cfg)
    rc = _relevance_ctx(ads)
    filtered = rc["filtered"]
    if filtered:
        pers = [p for p in pers_all if p["relevance"] == "relevant"]
        rc["pers_relevant"] = len(pers)
        rc["pers_unknown"] = sum(1 for p in pers_all if p["relevance"] == "unknown")
        n_eff = len(pers) + 0.5 * rc["pers_unknown"]
        ads_f = [r for r in ads if _rel(r["relevance"]) == "relevant"]
    else:
        pers, n_eff, ads_f = pers_all, len(pers_all), ads
        rc["pers_relevant"], rc["pers_unknown"] = 0, len(pers_all)
    pains, obj = _pain_count(conn, niche_slug, cfg)
    row = conn.execute("SELECT language FROM niches WHERE slug=?", (niche_slug,)).fetchone()
    niche_lang = ((row["language"] if row else "") or "").strip().lower()[:2]
    offers_all = _latest_offers(conn, niche_slug)
    offers = [o for o in offers_all if _rel(o["relevance"]) == "relevant"] if filtered else offers_all

    comps: dict[str, dict[str, Any]] = {
        "demand": _c_demand(ads, _num(n_eff), rc, w["demand"], cfg),
        "scaling": _c_scaling(pers, ads, w["scaling"], rc),
        "headroom": _c_headroom(ads_f if ads else ads, w["headroom"], cfg, rc),
        "pain": _c_pain(pains, obj, w["pain"], cfg),
        "offer_gap": _c_offer_gap(offers, pers, niche_lang, w["offer_gap"], cfg, rc, len(offers_all) - len(offers)),
    }
    comps["confidence"] = _c_confidence(conn, niche_slug, ads, dict(comps), w["confidence"], cfg, rc)
    total = round(min(100.0, sum(c["points"] for c in comps.values())), 2)

    minc = int(cfg.get("min_persistent_competitors", 3))
    if not ads:
        g1 = {"status": "sin_datos", "required": minc, "actual": None, "explanation": "Sin anuncios ingestados."}
    elif n_eff >= minc:
        g1 = {"status": "cumplido", "required": minc, "actual": _num(n_eff),
              "explanation": f"{_num(n_eff)} persistentes{' relevantes (sin clasificar a la mitad)' if filtered else ''} >= {minc}."}
    else:
        g1 = {"status": "no_cumplido", "required": minc, "actual": _num(n_eff),
              "explanation": f"Solo {_num(n_eff)} persistentes{' relevantes (sin clasificar a la mitad)' if filtered else ''} (< {minc})."}
    pmin = int(cfg.get("pain_gate_min", 3))
    pw = int(cfg.get("pain_min_words", 6))
    if pains + obj >= pmin:
        g2 = {"status": "cumplido", "required": pmin, "actual": pains + obj,
              "explanation": f"{pains + obj} evidencias distintas de dolor/objecion (>= {pmin})."}
    elif pains + obj >= 1:
        g2 = {"status": "no_cumplido", "required": pmin, "actual": pains + obj,
              "explanation": f"Solo {pains + obj} evidencia(s) distinta(s) de dolor/objecion de >= {pw} palabras (< {pmin})."}
    else:
        g2 = {"status": "sin_datos", "required": pmin, "actual": 0,
              "explanation": f"Cero evidencias distintas de dolor u objecion de >= {pw} palabras (no ingestadas o no encontradas)."}
    gates = {"persistent_competitors": g1, "pain_evidence": g2}
    statuses = [g["status"] for g in gates.values()]
    att, inv = float(cfg.get("score_attack", 65)), float(cfg.get("score_investigate", 45))
    insufficient = (not ads) or "sin_datos" in statuses
    # mejor caso: total + maximos de los componentes sin datos (no se imputa: el total mostrado sigue siendo el real)
    nd_names = [k for k, c in comps.items() if c["no_data"]]
    best_case = round(min(100.0, total + sum(comps[k]["max"] for k in nd_names)), 2)
    _hints = {"pain": "dolor (--subreddits / --radar-json / --objections-json)", "demand": "anuncios (--queries / --ads-json)",
              "scaling": "anuncios persistentes (--queries / --ads-json)", "headroom": "mas anunciantes activos (--queries)",
              "offer_gap": "ofertas observadas (etapa funnel)", "confidence": "anuncios ingestados"}
    missing_hint = [_hints.get(k, k) for k in nd_names]
    failed = [k for k, g in gates.items() if g["status"] != "cumplido"]
    conf = comps["confidence"]
    conf_ratio = (conf["points"] / conf["max"]) if conf["max"] else 0.0
    min_ratio = float(cfg.get("min_confidence_ratio_attack", 0.5))
    blocked = False
    if not failed and total >= att and conf_ratio < min_ratio:
        blocked = True
        verdict = "INVESTIGAR"
        reason = (f"Gates cumplidos y total {total:.1f} >= {att:g}, pero confianza {conf['points']:.1f}/{conf['max']:.0f} "
                  f"({conf_ratio:.0%} < {min_ratio:.0%}): no se puede ATACAR con tan poca cobertura de datos. "
                  + _confidence_gaps(conf))
    elif not failed and total >= att:
        verdict, reason = "ATACAR", f"Todos los gates cumplidos y total {total:.1f} >= {att:g}."
    elif total < inv and ads and best_case >= inv:
        verdict = "INVESTIGAR"
        insufficient = True
        reason = (f"Total {total:.1f} < {inv:g}, pero faltan datos nunca consultados: el mejor caso seria {best_case:.1f} >= {inv:g}. "
                  "No se descarta por lo que no se pidio. Falta: " + "; ".join(missing_hint) + ".")
    elif total < inv and ads:
        verdict = "DESCARTAR"
        reason = f"Total {total:.1f} < {inv:g} con {len(ads)} anuncios ingestados"
        reason += (f" (mejor caso {best_case:.1f} < {inv:g} aun completando {', '.join(nd_names)})." if nd_names else ".")
        if failed:
            reason += f" Gate sin cumplir: {failed[0]} ({gates[failed[0]]['explanation']})"
    else:
        verdict = "INVESTIGAR"
        if not ads:
            reason = "Faltan datos: no hay anuncios ingestados, no se puede afirmar nada del nicho."
        elif failed:
            g = failed[0]
            reason = (f"Gate {g} {gates[g]['status']} ({gates[g]['explanation']}) impide ATACAR; total {total:.1f}.")
        else:
            reason = f"Total {total:.1f} entre {inv:g} y {att:g}: falta evidencia para atacar."
    insufficient_flag = bool(insufficient)

    result = {
        "niche": niche_slug, "scored_at": common.now_iso(), "total": total, "verdict": verdict,
        "verdict_reason": reason, "insufficient_data": insufficient_flag, "best_case_total": best_case,
        "components": comps, "gates": gates, "relevance_filtered": filtered, "blocked_by_confidence": blocked,
        "relevance": {**rc["counts"], "excluded": rc["excluded"]},
        "destinations": _destinations(pers if filtered else pers_all, filtered),
        "label": "heuristica v0 sin calibrar",
        "weights": {k: round(v, 2) for k, v in w.items()},
    }
    if save:
        cfg_used = {k: cfg.get(k) for k in ("persistent_days", "min_persistent_competitors", "score_attack",
                                              "score_investigate", "score_weights")}
        cfg_used["niche_language"] = niche_lang
        cfg_used["verdict_reason"] = reason
        cfg_used["insufficient_data"] = insufficient_flag
        cfg_used["best_case_total"] = best_case
        cfg_used["relevance_filtered"] = filtered
        cfg_used["blocked_by_confidence"] = blocked
        conn.execute(
            "INSERT INTO niche_scores(niche_slug, scored_at, total, verdict, components_json, gates_json, config_json) VALUES(?,?,?,?,?,?,?)",
            (niche_slug, result["scored_at"], total, verdict, json.dumps(comps, ensure_ascii=False),
             json.dumps(gates, ensure_ascii=False), json.dumps(cfg_used, ensure_ascii=False)))
        conn.commit()
    return result


def rank_niches(conn: sqlite3.Connection, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Ultimo score guardado de cada nicho, ordenado por total desc."""
    out = []
    for r in conn.execute(
            """SELECT s.* FROM niche_scores s WHERE s.id=(SELECT MAX(id) FROM niche_scores s2 WHERE s2.niche_slug=s.niche_slug)"""):
        try:
            extra = json.loads(r["config_json"] or "{}")
        except ValueError:
            extra = {}
        out.append({"relevance_filtered": extra.get("relevance_filtered"), "verdict_reason": extra.get("verdict_reason", ""), "insufficient_data": extra.get("insufficient_data"),
                    "niche": r["niche_slug"], "scored_at": r["scored_at"], "total": r["total"], "verdict": r["verdict"],
                    "components": json.loads(r["components_json"] or "{}"), "gates": json.loads(r["gates_json"] or "{}")})
    out.sort(key=lambda d: d["total"], reverse=True)
    return out


# --------------------------------------------------------------------------- reporte

def ranking_html(ranking: list[dict[str, Any]], cfg: dict[str, Any]) -> str:
    esc = common.esc
    rows = []
    for r in ranking:
        cells = [r["niche"], f"{r['total']:.1f}", r["verdict"]]
        for k in COMPONENTS:
            c = r["components"].get(k) or {}
            cells.append(common.Raw(f"{c.get('points', 0):.1f}/{c.get('max', 0):.0f}" + (" <span class=\"muted\">(sin datos)</span>" if c.get("no_data") else "")))
        g = r["gates"]
        cells.append("; ".join(f"{k}: {v['status']}" for k, v in g.items()))
        cells.append(r.get("verdict_reason", ""))
        rows.append(cells)
    headers = ["Nicho", "Total", "Veredicto"] + COMPONENTS + ["Gates", "Motivo del veredicto"]
    sec1 = common.note_box(
        "Heuristica v0 sin calibrar: no existe formula publicada; los subcomponentes se guardan en intel.db para "
        "recalibrar con datos propios. Demanda (anunciantes persistentes) y saturacion (concentracion del top 3) van separadas.",
        "warn", "Aviso.") + common.table(headers, rows, numeric_cols=range(1, 2))
    expl = []
    for r in ranking:
        lines = "".join(f"<li><strong>{esc(k)}</strong>: {esc((r['components'].get(k) or {}).get('explanation', ''))}</li>" for k in COMPONENTS)
        expl.append(f"<h3>{esc(r['niche'])}</h3><ul>{lines}</ul>")
    sec2 = "".join(expl) or '<p class="muted">Sin nichos puntuados.</p>'
    return common.render_page(
        "Ranking de nichos", "BUILD 08 // SCORE DE NICHO",
        f"Score aditivo 0-100 (ATACAR >= {cfg.get('score_attack', 65)}, INVESTIGAR >= {cfg.get('score_investigate', 45)}). Heuristica v0 sin calibrar.",
        [{"num": "01", "title": "Comparativa por componente", "html": sec1},
         {"num": "02", "title": "Explicacion de cada componente", "html": sec2}])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score de nicho v0 (heuristica sin calibrar)")
    ap.add_argument("--niche")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--db")
    ap.add_argument("--config")
    ap.add_argument("--reports-dir")
    a = ap.parse_args(argv)
    if not a.niche and not a.all:
        ap.error("indica --niche <slug> o --all")
    cfg = common.load_config(a.config)
    conn = intel_db.connect(a.db)
    try:
        if a.niche:
            res = score_niche(conn, a.niche, cfg)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        for r in conn.execute("SELECT slug FROM niches ORDER BY slug").fetchall():
            score_niche(conn, r["slug"], cfg)
        ranking = rank_niches(conn, cfg)
        path = common.write_report("ranking-nichos", ranking_html(ranking, cfg), a.reports_dir)
        for r in ranking:
            print(f"{r['total']:6.1f}  {r['verdict']:<10} {r['niche']}")
        print(f"Reporte: {path}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
