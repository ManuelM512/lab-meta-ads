#!/usr/bin/env python3
"""Memo de oportunidad de una pagina por nicho (Build 08).

Salida: ``reportes/memo-<slug>.html`` + ``intel-data/<slug>/memo.json``. Nueve secciones numeradas.
Nada se rellena: una seccion sin datos dice "sin datos todavia" y el comando que la genera.

API:
    build_memo(conn, niche_slug, cfg, provider="auto", ltv_usd=None, margin_pct=None, reports_dir=None) -> dict
CLI:
    python opportunity_memo.py --niche <slug> [--db PATH] [--provider auto|none|claude-cli|...]
                               [--ltv USD] [--margin 0.75] [--reports-dir DIR]

Tesis y cuña: con motor IA (``ai.run_json`` tier "smart") cada afirmacion debe traer una cita literal que
se verifica con ``intel_db.find_quote``; las que no verifican se descartan y se informa el conteo. Sin
motor, o si no sobrevive ninguna afirmacion, se arman de forma deterministica y se marcan "generado sin IA".

Desvio documentado: si se pasa ``reports_dir``, memo.json se escribe en ``<reports_dir>/intel-data/<slug>/``
(para no ensuciar el repo en pruebas); sin ``reports_dir`` va a ``REPO_ROOT/intel-data/<slug>/``.
``margin_pct`` es fraccion 0-1 (0.75); se normaliza con ``common.norm_margin`` (un valor en (1,100] se divide por 100 con aviso en ``warnings``; fuera de (0,100] -> ValueError).
Relevancia: secciones 02 y 03 solo usan anunciantes no irrelevantes (relevance.py); 'excluidos por relevancia' se lista para corregir con
``relevance.py --set``. Citas de tesis/cuña: >=4 terminos de contenido (sin stopwords es/en), se descartan las contenidas en otra ya
aceptada, y una cita del copy de un anuncio (source_type 'ad') solo sustenta afirmaciones de tipo 'anuncio', nunca de dolor. Claves opcionales de config: memo_ai_corpus_items (40),
memo_ai_timeout_s (180), memo_recent_changes (10).
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai  # noqa: E402
import common  # noqa: E402
import intel_db  # noqa: E402
import niche_score  # noqa: E402
import relevance  # noqa: E402

esc, Raw = common.esc, common.Raw
SECTIONS = [
    ("01", "Veredicto y score"), ("02", "Evidencia de demanda"), ("03", "Como se anuncian"),
    ("04", "Ofertas observadas"), ("05", "Dolores y objeciones"), ("06", "Cuña propuesta"),
    ("07", "Economia"), ("08", "Riesgos y checklist legal/IP"), ("09", "Criterio de muerte pre-registrado"),
]
SIN_DATOS = "sin datos todavia"

LEGAL_CHECKLIST = [
    "Scraping solo de paginas publicas, sin login, con pausa entre requests y respetando robots.txt en landings.",
    "No copiar copy, assets ni testimonios de competidores: se analizan estructuras, no se republican.",
    "Sin reseñas ni escasez falsas; la preventa lleva fecha de entrega y reembolso explicitos.",
    "Copy sin atributos personales en segunda persona ni resultados con plazo.",
    "Sin 'garantizado', '100%' ni 'sin riesgo' en el copy.",
    "Ningun dato privado (socios, clientes piloto, tokens) en fixtures ni reportes.",
    "Los terminos de Meta prohiben la recoleccion automatizada sin permiso: riesgo asumido y documentado.",
    "Pasar el copy final por compliance_lint.py (incluye chequeo anti-copia de n-gramas) antes de publicar.",
]


def _nodata(what: str, cmd: str) -> str:
    return common.note_box(f"{what}: {SIN_DATOS}. Se genera con: {cmd}", "warn")


def _rows(conn: sqlite3.Connection, q: str, *p: Any) -> list[sqlite3.Row]:
    return conn.execute(q, p).fetchall()


# --------------------------------------------------------------------------- secciones (datos)

def _copy_patterns(conn: sqlite3.Connection, slug: str) -> dict[str, Any]:
    ads = _rows(conn, "SELECT a.body, a.title, a.cta_text, a.copy_fingerprint FROM ads a LEFT JOIN competitors c ON c.id=a.competitor_id "
                      "WHERE a.niche_slug=? AND COALESCE(c.relevance,'unknown')<>'irrelevant'", slug)
    cta = Counter((r["cta_text"] or "").strip() for r in ads if (r["cta_text"] or "").strip())
    opens: Counter = Counter()
    titles: Counter = Counter()
    for r in ads:
        words = re.findall(r"\S+", (r["body"] or "").strip())
        if len(words) >= 3:
            opens[" ".join(words[:6]).rstrip(".,;:!?").lower()] += 1
        if (r["title"] or "").strip():
            titles[r["title"].strip()] += 1
    return {
        "ctas": cta.most_common(5),
        "openings": [(k, v) for k, v in opens.most_common(5) if v >= 2],
        "titles": [(k, v) for k, v in titles.most_common(5) if v >= 2],
        "copy_groups": sum(1 for _, v in Counter(r["copy_fingerprint"] for r in ads if r["copy_fingerprint"]).items() if v >= 2),
        "ads": len(ads),
    }


def _hooks(conn: sqlite3.Connection, slug: str) -> list[dict[str, Any]]:
    out = []
    for r in _rows(conn, "SELECT h.text, h.angle, h.format, h.ad_archive_id, c.page_name FROM hooks h "
                         "LEFT JOIN ads a ON a.niche_slug=h.niche_slug AND a.ad_archive_id=h.ad_archive_id "
                         "LEFT JOIN competitors c ON c.id=a.competitor_id WHERE h.niche_slug=? AND h.source='competitor' "
                         "AND COALESCE(c.relevance,'unknown')<>'irrelevant' LIMIT 20", slug):
        out.append({"hook": r["text"], "angle": r["angle"] or "", "format": r["format"] or "",
                    "ad": r["ad_archive_id"] or "", "advertiser": r["page_name"] or ""})
    return out


def _angles(conn: sqlite3.Connection, slug: str) -> list[tuple[str, int]]:
    return Counter(r["core_angle"].strip() for r in _rows(
        conn, "SELECT t.core_angle FROM ad_teardowns t LEFT JOIN ads a ON a.niche_slug=t.niche_slug AND a.ad_archive_id=t.ad_archive_id "
              "LEFT JOIN competitors c ON c.id=a.competitor_id WHERE t.niche_slug=? AND TRIM(COALESCE(t.core_angle,''))<>'' "
              "AND COALESCE(c.relevance,'unknown')<>'irrelevant'", slug)).most_common(6)


def _offers(conn: sqlite3.Connection, slug: str) -> list[dict[str, Any]]:
    return [dict(r) for r in _rows(
        conn, """SELECT c.page_name, l.canonical_url, o.promise, o.price_amount, o.price_currency, o.billing,
                        o.guarantee_type, o.guarantee_days, o.urgency, o.confidence
                 FROM observed_offers o JOIN landings l ON l.id=o.landing_id LEFT JOIN competitors c ON c.id=l.competitor_id
                 WHERE l.niche_slug=? AND o.id=(SELECT MAX(o2.id) FROM observed_offers o2 WHERE o2.landing_id=o.landing_id)
                 ORDER BY c.page_name""", slug)]


def _excluded(conn: sqlite3.Connection, slug: str) -> list[dict[str, str]]:
    return [{"page_name": r["page_name"], "role": r["relevance_role"] or "", "reason": r["relevance_reason"] or "",
             "source": r["relevance_source"] or ""}
            for r in _rows(conn, "SELECT page_name, relevance_role, relevance_reason, relevance_source FROM competitors "
                                 "WHERE niche_slug=? AND relevance='irrelevant' ORDER BY page_name", slug)]


def _dest_reading(d: dict[str, Any]) -> str:
    n = d.get("total", 0)
    if not n:
        return "Destinos: sin persistentes que medir."
    labels = {"web_propia": "web propia", "whatsapp": "WhatsApp", "redes_sociales": "redes sociales", "sin_destino": "sin destino"}
    parts = ", ".join(f"{d[k]} {labels[k]}" for k in labels if d.get(k))
    top = max(labels, key=lambda k: d.get(k, 0))
    msg = {"web_propia": "la mayoria vende desde web propia: hay embudos que estudiar con funnel_spy.py.",
           "whatsapp": "la mayoria cierra por WhatsApp: el embudo web aporta poco, mirar el guion de conversacion.",
           "redes_sociales": "la mayoria manda a redes sociales: no hay landing que analizar.",
           "sin_destino": "la mayoria no declara destino: faltan datos de link."}[top]
    return f"De {n} {d.get('basis', 'persistentes')}: {parts}; {msg}"


def _changes(conn: sqlite3.Connection, slug: str, n: int) -> list[dict[str, Any]]:
    return [dict(r) for r in _rows(
        conn, """SELECT e.detected_at, e.field, e.old_value, e.new_value, l.canonical_url FROM change_events e
                 JOIN landings l ON l.id=e.landing_id WHERE l.niche_slug=? ORDER BY e.detected_at DESC, e.id DESC LIMIT ?""", slug, n)]


def _pains_objs(conn: sqlite3.Connection, slug: str) -> dict[str, Any]:
    pains = [{"quote": r["quote"], "source": r["source"] or "", "url": r["url"] or "", "score": r["score"]}
             for r in _rows(conn, "SELECT quote, source, url, score FROM pains WHERE niche_slug=? AND TRIM(COALESCE(quote,''))<>'' "
                                  "ORDER BY COALESCE(score,0) DESC LIMIT 8", slug)]
    objs = []
    for r in _rows(conn, "SELECT category, label, count, quotes_json, suggested_angle, source FROM objections "
                         "WHERE niche_slug=? ORDER BY COALESCE(count,0) DESC", slug):
        try:
            qs = json.loads(r["quotes_json"] or "[]")
        except ValueError:
            qs = []
        quotes = [{"text": q.get("text", ""), "url": q.get("url", "")} if isinstance(q, dict) else {"text": str(q), "url": ""} for q in qs]
        objs.append({"category": r["category"], "label": r["label"], "count": r["count"] or len(quotes), "quotes": quotes,
                     "suggested_angle": r["suggested_angle"] or "", "source": r["source"] or ""})
    return {"pains": pains, "objections": objs}


# --------------------------------------------------------------------------- tesis y cuña

def _deterministic(score: dict[str, Any], pers: list, po: dict[str, Any]) -> dict[str, Any]:
    comps = score["components"]
    cand = [(k, c) for k, c in comps.items() if k in ("scaling", "headroom", "pain", "offer_gap") and not c["no_data"] and c["max"] > 0]
    best = max(cand, key=lambda kc: kc[1]["points"] / kc[1]["max"]) if cand else None
    thesis = []
    if pers:
        thesis.append({"claim": f"{len(pers)} anunciantes sostienen anuncios de larga duracion "
                                f"(el mas longevo: {pers[0]['page_name']}, {pers[0]['top_days']} dias).",
                       "quote": "", "verified": None})
    if best:
        thesis.append({"claim": f"Mayor brecha del score: {best[0]} ({best[1]['points']:.1f}/{best[1]['max']:.0f}). {best[1]['explanation']}",
                       "quote": "", "verified": None})
    wedge = []
    if po["objections"]:
        o = po["objections"][0]
        q = next((x for x in o["quotes"] if x["text"]), None)
        wedge.append({"claim": f"Atacar la objecion mas frecuente: '{o['label']}' ({o['count']} menciones)."
                               + (f" Angulo sugerido: {o['suggested_angle']}" if o["suggested_angle"] else ""),
                      "quote": q["text"] if q else "", "source": q["url"] if q else "", "source_type": "objection" if q else "", "verified": True if q else None})
    return {"thesis": thesis, "wedge": wedge, "generated_by": "sin IA", "dropped": 0, "kept": 0}


_SEARCH_ORDER = ("pains", "objections", "transcripts", "offers", "ads")
MIN_QUOTE_TERMS = 4


def _verify_quote(corpus: dict[str, Any], quote: str, accepted: list[str]) -> tuple[dict[str, Any] | None, str]:
    """(ref, motivo). ref=None si no verifica. Exige >=4 terminos de contenido, cita literal en el corpus
    (prefiriendo fuentes que no son copy de anuncios) y que no este contenida en una cita ya aceptada."""
    q = str(quote or "").strip()
    if len(relevance._terms(q)) < MIN_QUOTE_TERMS:
        return None, "cita demasiado corta"
    qn = intel_db._norm(q)
    if any(qn in prev for prev in accepted):
        return None, "cita contenida en otra ya aceptada"
    for key in _SEARCH_ORDER:
        ref = intel_db.find_quote({key: corpus.get(key, [])}, q)
        if ref:
            return {**ref, "kind": ref.get("kind") or key.rstrip("s")}, ""
    return None, "cita no encontrada"


def _ai_claims(conn: sqlite3.Connection, slug: str, score: dict[str, Any], pers: list, provider: str,
               cfg: dict[str, Any]) -> dict[str, Any] | None:
    corpus = intel_db.niche_corpus(conn, slug)
    bad_ads = {r["ad_archive_id"] for r in _rows(
        conn, "SELECT a.ad_archive_id FROM ads a JOIN competitors c ON c.id=a.competitor_id "
              "WHERE a.niche_slug=? AND c.relevance='irrelevant'", slug)}
    corpus["ads"] = [it for it in corpus["ads"] if it["ref"].get("id") not in bad_ads]
    cap = int(cfg.get("memo_ai_corpus_items", 40))
    lines = []
    for kind in ("pains", "objections", "ads", "offers", "transcripts"):
        for it in corpus[kind][:cap]:
            lines.append(f"[{kind}] {it['text'][:300]}")
    if not lines:
        return None
    summary = {"total": score["total"], "verdict": score["verdict"],
               "components": {k: {"points": c["points"], "max": c["max"], "no_data": c["no_data"], "explanation": c["explanation"]}
                              for k, c in score["components"].items()},
               "persistent_advertisers": [{"name": p["page_name"], "top_days": p["top_days"]} for p in pers[:8]]}
    prompt = (
        "Eres analista de oportunidades de negocio. Con el score y el corpus, redacta una tesis y una cuña de entrada.\n"
        "REGLAS: cada afirmacion DEBE ir con una cita LITERAL copiada tal cual de una linea del corpus (substring exacto, "
        "sin parafrasear ni traducir) de al menos 4 palabras con contenido. No inventes datos. Si no hay cita literal que la "
        "respalde, no la incluyas. Cada afirmacion lleva \"kind\": \"dolor\" (el cliente sufre algo; la cita DEBE venir de "
        "[pains], [objections] o [transcripts], nunca de [ads]) o \"anuncio\" (como se anuncian los competidores; la cita "
        "puede venir de [ads]).\n"
        'Responde SOLO JSON: {"thesis":[{"claim":"...","quote":"...","kind":"dolor"}],"wedge":[{"claim":"...","quote":"...","kind":"dolor"}]} '
        "(maximo 3 por lista).\n\nSCORE:\n" + json.dumps(summary, ensure_ascii=False) + "\n\nCORPUS:\n" + "\n".join(lines))
    res = ai.run_json(prompt, tier="smart", provider=provider, timeout_s=int(cfg.get("memo_ai_timeout_s", 180)))
    if not res.get("ok") or not isinstance(res.get("data"), dict):
        return None
    kept = dropped = 0
    reasons: Counter = Counter()
    accepted: list[str] = []
    out: dict[str, Any] = {"generated_by": f"IA ({res.get('provider', '?')})"}
    for key in ("thesis", "wedge"):
        good = []
        for item in (res["data"].get(key) or []):
            if not isinstance(item, dict) or not str(item.get("claim") or "").strip():
                dropped += 1
                reasons["afirmacion invalida"] += 1
                continue
            ref, why = _verify_quote(corpus, str(item.get("quote") or ""), accepted)
            kind = "anuncio" if str(item.get("kind") or "").strip().lower() == "anuncio" else "dolor"
            if ref and ref["kind"] == "ad" and kind == "dolor":
                ref, why = None, "cita de copy de anuncio no prueba dolor del cliente"
            if ref:
                accepted.append(intel_db._norm(str(item["quote"])))
                good.append({"claim": str(item["claim"]).strip(), "quote": str(item["quote"]).strip(), "ref": ref,
                             "source": ref.get("url", ""), "source_type": ref["kind"], "claim_kind": kind, "verified": True})
                kept += 1
            else:
                dropped += 1
                reasons[why] += 1
        out[key] = good
    out["kept"], out["dropped"], out["dropped_reasons"] = kept, dropped, dict(reasons)
    if kept == 0:
        return None if dropped == 0 else {**out, "all_dropped": True}
    return out


# --------------------------------------------------------------------------- economia

def _economy(cfg: dict[str, Any], ltv: float | None, margin: float | None) -> dict[str, Any]:
    ratio = float(cfg.get("ltv_cpa_min", 3))
    bud = cfg.get("test_budget_usd", [100, 300])
    eco: dict[str, Any] = {"ltv_cpa_min": ratio, "test_budget_usd": bud, "test_window_hours": cfg.get("test_window_hours", 48),
                           "ltv_usd": ltv, "margin_pct": margin}
    if ltv is not None and margin is not None:
        eco["cpa_max_usd"] = round(ltv * margin / ratio, 2)
        eco["ltv_cpa_min_ok"] = f"LTV/CPA >= {ratio:g}"
    return eco


def _death(cfg: dict[str, Any]) -> list[tuple[str, str]]:
    bud = cfg.get("test_budget_usd", [100, 300])
    return [
        ("Presupuesto maximo del test", f"{bud[0]}-{bud[1]} USD en {cfg.get('test_window_hours', 48)} h; no se supera."),
        ("CTR minimo", f">= {cfg.get('ctr_min_pct')} %"),
        ("Hook rate minimo (video)", f">= {cfg.get('hook_rate_min_pct')} %"),
        ("Finalizacion del quiz", f">= {cfg.get('quiz_completion_min_pct')} %"),
        ("Tasa de deposito/preventa", f">= {cfg.get('deposit_rate_min_pct')} %"),
        ("Preventas minimas", f">= {cfg.get('min_presales')}"),
        ("Clics minimos para decidir", f">= {cfg.get('min_clicks_decide')} (con menos: SIN_EVIDENCIA, no 'muerto')"),
        ("LTV/CPA minimo", f">= {cfg.get('ltv_cpa_min')}"),
    ]


# --------------------------------------------------------------------------- build

def build_memo(conn: sqlite3.Connection, niche_slug: str, cfg: dict[str, Any], provider: str = "auto",
               ltv_usd: float | None = None, margin_pct: float | None = None,
               reports_dir: str | Path | None = None) -> dict[str, Any]:
    slug = niche_slug
    margin_pct, warn = common.norm_margin(margin_pct)
    warnings = [warn] if warn else []
    score = niche_score.score_niche(conn, slug, cfg, save=True)
    pers_all = niche_score.persistent_advertisers(conn, slug, cfg)
    pers = [p for p in pers_all if p["relevance"] != "irrelevant"]
    excluded = _excluded(conn, slug)
    cp, hooks, angles = _copy_patterns(conn, slug), _hooks(conn, slug), _angles(conn, slug)
    offers, changes = _offers(conn, slug), _changes(conn, slug, int(cfg.get("memo_recent_changes", 10)))
    po = _pains_objs(conn, slug)
    eco = _economy(cfg, ltv_usd, margin_pct)

    claims = None
    if (provider or "auto").lower() != "none":
        claims = _ai_claims(conn, slug, score, pers, provider, cfg)
    ai_note = ""
    if claims is None or claims.get("all_dropped"):
        if claims:
            ai_note = f"La IA propuso {claims['dropped']} afirmaciones y ninguna verifico su cita; se usa la version determinista."
        claims = _deterministic(score, pers, po)

    d = {"niche": slug, "score": score, "persistent_advertisers": pers, "excluded_by_relevance": excluded, "destinations": score.get("destinations"),
         "relevance_filtered": score.get("relevance_filtered"), "copy_patterns": cp, "hooks": hooks, "angles": angles,
         "offers": offers, "changes": changes, "pains_objections": po, "claims": claims, "economy": eco,
         "death_criteria": _death(cfg), "legal_checklist": LEGAL_CHECKLIST, "sections": [f"{n} {t}" for n, t in SECTIONS], "warnings": warnings}

    # ---- HTML
    secs: list[dict[str, str]] = []
    verdict_tone = {"ATACAR": "teal", "INVESTIGAR": "", "DESCARTAR": "accent"}.get(score["verdict"], "")
    gates = "".join(f"<li><strong>{esc(k)}</strong>: {esc(v['status'])} - {esc(v['explanation'])}</li>" for k, v in score["gates"].items())
    comp_rows = [[k, f"{c['points']:.1f}/{c['max']:.0f}", "sin datos" if c["no_data"] else "ok", c["explanation"]]
                 for k, c in score["components"].items()]
    s1 = (common.kpi_band([{"label": "Veredicto", "value": score["verdict"], "tone": verdict_tone},
                           {"label": "Score", "value": f"{score['total']:.1f}/100", "note": "heuristica v0 sin calibrar"}])
          + common.note_box(score["verdict_reason"] + (" Datos insuficientes." if score["insufficient_data"] else ""), "", "Motivo.")
          + ("" if score.get("relevance_filtered") else common.note_box(
              f"Sin filtro de relevancia: los anunciantes no fueron clasificados, el score puede incluir ruido ajeno al nicho. "
              f"Clasificar con: python relevance.py --niche {slug}", "warn", "Aviso."))
          + common.table(["Componente", "Puntos", "Datos", "Explicacion"], comp_rows, numeric_cols=(1,))
          + f"<h3>Gates</h3><ul>{gates}</ul>")
    secs.append({"num": "01", "title": SECTIONS[0][1], "html": s1})

    if pers:
        s2 = common.table(["Anunciante", "Anuncio mas longevo", "Dias", "Variantes", "Duplicados", "Activos", "Link"],
                          [[p["page_name"] + (" (sin clasificar)" if p["relevance"] == "unknown" and score.get("relevance_filtered") else ""),
                            p["top_title"] or p["top_ad_id"], p["top_days"], p["top_variants"], p["top_duplicates"],
                            p["active_ads"], Raw(f'<a href="{esc(p["ad_library_url"])}">Ad Library</a>')] for p in pers],
                          numeric_cols=(2, 3, 4, 5))
    else:
        s2 = _nodata("Anunciantes persistentes", f"python skills/ad-spy/scripts/spy_meta.py ... y python intel_db.py ingest --niche {slug} --ads-json <ads.json>")
    if score.get("destinations"):
        s2 += f"<h3>Destinos de los anuncios</h3><p>{esc(_dest_reading(score['destinations']))}</p>"
    if excluded:
        s2 += ("<h3>Excluidos por relevancia</h3>"
               + common.table(["Anunciante", "Rol", "Razon", "Origen"], [[e["page_name"], e["role"], e["reason"], e["source"]] for e in excluded])
               + f'<p class="muted">Para corregir: python relevance.py --niche {esc(slug)} --set "Nombre=relevant".</p>')
    secs.append({"num": "02", "title": SECTIONS[1][1], "html": s2})

    s3 = ""
    if hooks:
        s3 += "<h3>Hooks de competidores</h3>" + common.table(
            ["Hook", "Angulo", "Formato", "Anunciante"], [[h["hook"], h["angle"], h["format"], h["advertiser"]] for h in hooks])
    else:
        s3 += _nodata("Hooks y teardowns", f"python skills/ad-spy/scripts/teardown_video.py ... y python intel_db.py ingest --niche {slug} --teardowns-json <teardowns.json>")
    if angles:
        s3 += "<h3>Angulos mas repetidos</h3>" + common.table(["Angulo", "Anuncios"], angles, numeric_cols=(1,))
    if cp["ads"]:
        s3 += "<h3>Patrones de copy y CTA</h3>" + common.table(
            ["Patron", "Tipo", "Repeticiones"],
            [[k, "CTA", v] for k, v in cp["ctas"]] + [[k, "apertura del cuerpo", v] for k, v in cp["openings"]]
            + [[k, "titulo", v] for k, v in cp["titles"]], numeric_cols=(2,))
        s3 += f"<p>{cp['copy_groups']} grupos de copy repetido (copy_fingerprint) en {cp['ads']} anuncios.</p>"
    secs.append({"num": "03", "title": SECTIONS[2][1], "html": s3})

    if offers:
        s4 = common.table(["Competidor", "Promesa", "Precio", "Garantia", "Urgencia"],
                          [[o["page_name"] or o["canonical_url"], o["promise"] or "not_found",
                            (f"{o['price_amount']:g} {o['price_currency'] or ''}".strip() if o["price_amount"] is not None else "not_found")
                            + (f" / {o['billing']}" if o["billing"] else ""),
                            (f"{o['guarantee_type']} {o['guarantee_days'] or ''}".strip() if o["guarantee_type"] else "not_found"),
                            o["urgency"] or "not_found"] for o in offers])
    else:
        s4 = _nodata("Ofertas observadas", f"python funnel_spy.py --niche {slug}")
    if changes:
        s4 += "<h3>Cambios recientes</h3>" + common.table(
            ["Fecha", "Campo", "Antes", "Despues", "Landing"],
            [[c["detected_at"], c["field"], c["old_value"], c["new_value"], c["canonical_url"]] for c in changes])
    else:
        s4 += f"<p class=\"muted\">Cambios (change_events): {SIN_DATOS}; se generan al re-ejecutar funnel_spy.py sobre las mismas landings.</p>"
    secs.append({"num": "04", "title": SECTIONS[3][1], "html": s4})

    if po["pains"] or po["objections"]:
        s5 = ""
        if po["objections"]:
            rows = []
            for o in po["objections"]:
                for q in (o["quotes"] or [{"text": "", "url": ""}]):
                    rows.append([o["category"], o["label"], o["count"], q["text"], q["url"] or o["source"]])
            s5 += "<h3>Objeciones</h3>" + common.table(["Categoria", "Objecion", "Menciones", "Cita literal", "Fuente"], rows, numeric_cols=(2,))
        if po["pains"]:
            s5 += "<h3>Dolores</h3>" + common.table(["Cita literal", "Fuente", "URL"], [[p["quote"], p["source"], p["url"]] for p in po["pains"]])
    else:
        s5 = _nodata("Dolores y objeciones", f"python skills/pain-hunter/scripts/radar.py ... y python intel_db.py ingest --niche {slug} --radar-json <radar.json> --objections-json <objections.json>")
    secs.append({"num": "05", "title": SECTIONS[4][1], "html": s5})

    def claim_list(items: list[dict[str, Any]]) -> str:
        if not items:
            return f"<p class=\"muted\">{SIN_DATOS}</p>"
        li = ""
        for c in items:
            st = c.get("source_type") or ""
            q = (f" <em>&laquo;{esc(c['quote'])}&raquo;</em> ({esc(', '.join(x for x in (st and 'fuente: ' + st, c.get('source')) if x))})"
                 if c.get("quote") else "")
            li += f"<li>{esc(c['claim'])}{q}</li>"
        return f"<ul>{li}</ul>"

    gen = claims["generated_by"]
    tag = "generado sin IA" if gen == "sin IA" else f"generado con {gen}; citas verificadas por codigo"
    cnt = f" Afirmaciones verificadas: {claims['kept']}; descartadas por cita no verificable: {claims['dropped']}." if gen != "sin IA" else ""
    s6 = (common.note_box(tag + "." + cnt + (" " + ai_note if ai_note else ""), "teal" if gen != "sin IA" else "warn", "Origen.")
          + "<h3>Tesis</h3>" + claim_list(claims["thesis"]) + "<h3>Cuña</h3>" + claim_list(claims["wedge"]))
    secs.append({"num": "06", "title": SECTIONS[5][1], "html": s6})

    if "cpa_max_usd" in eco:
        s7 = "".join(common.note_box(w, "warn", "Aviso.") for w in warnings) + common.table(["Concepto", "Valor"], [
            ["LTV", f"{ltv_usd:g} USD"], ["Margen (fraccion)", f"{margin_pct:g}"],
            ["CPA maximo (LTV x margen / ratio)", f"{eco['cpa_max_usd']:g} USD"], ["LTV/CPA minimo", f"{eco['ltv_cpa_min']:g}"],
            ["Presupuesto de test", f"{eco['test_budget_usd'][0]}-{eco['test_budget_usd'][1]} USD en {eco['test_window_hours']} h"]],
            numeric_cols=(1,))
    else:
        s7 = ("".join(common.note_box(w, "warn", "Aviso.") for w in warnings) + _nodata("CPA maximo", f"python opportunity_memo.py --niche {slug} --ltv <USD> --margin <0-1>")
              + common.table(["Concepto", "Valor"], [["LTV/CPA minimo", f"{eco['ltv_cpa_min']:g}"],
                             ["Presupuesto de test", f"{eco['test_budget_usd'][0]}-{eco['test_budget_usd'][1]} USD en {eco['test_window_hours']} h"]]))
    secs.append({"num": "07", "title": SECTIONS[6][1], "html": s7})

    risks = []
    if score["components"]["confidence"]["no_data"] or score["components"]["confidence"]["points"] < score["components"]["confidence"]["max"] / 2:
        risks.append("Confianza baja del score: hay componentes sin datos o poca cobertura de landings.")
    risks += [f"Gate {k}: {v['status']} ({v['explanation']})" for k, v in score["gates"].items() if v["status"] != "cumplido"]
    risks.append("Longevidad de anuncio no prueba rentabilidad: es una senal, no una validacion.")
    s8 = ("<h3>Riesgos del nicho</h3><ul>" + "".join(f"<li>{esc(r)}</li>" for r in risks) + "</ul>"
          + "<h3>Checklist legal / IP</h3><ul>" + "".join(f"<li>[ ] {esc(r)}</li>" for r in LEGAL_CHECKLIST) + "</ul>")
    secs.append({"num": "08", "title": SECTIONS[7][1], "html": s8})

    secs.append({"num": "09", "title": SECTIONS[8][1],
                 "html": common.note_box("Pre-registrado antes de gastar. Con 0-2 conversiones el resultado es SIN_EVIDENCIA, no 'muerto'.", "", "Regla.")
                 + common.table(["Criterio", "Umbral"], _death(cfg))})

    html = common.render_page(f"Memo de oportunidad: {slug}", "BUILD 08 // MEMO",
                              f"Veredicto {score['verdict']} con score {score['total']:.1f}/100 (heuristica v0 sin calibrar). {score['verdict_reason']}", secs)
    rp = common.write_report(f"memo-{slug}", html, reports_dir)
    if reports_dir:
        ddir = Path(reports_dir) / "intel-data" / common.slugify(slug)
        ddir.mkdir(parents=True, exist_ok=True)
    else:
        ddir = common.data_dir(slug)
    jp = ddir / "memo.json"
    jp.write_text(json.dumps(d, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    d["paths"] = {"html": str(rp), "json": str(jp)}
    return d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Memo de oportunidad por nicho")
    ap.add_argument("--niche", required=True)
    ap.add_argument("--db")
    ap.add_argument("--config")
    ap.add_argument("--provider", default="auto")
    ap.add_argument("--ltv", type=float)
    ap.add_argument("--margin", type=float, help="margen como fraccion 0-1, ej. 0.75 (valores 1-100 se tratan como porcentaje con aviso)")
    ap.add_argument("--reports-dir")
    a = ap.parse_args(argv)
    try:  # validacion temprana con la misma funcion que usa build_memo (que la aplica de nuevo y guarda el aviso)
        _, margin_warn = common.norm_margin(a.margin)
    except ValueError as exc:
        ap.error(str(exc))
    if margin_warn:
        print(f"Aviso: {margin_warn}", file=sys.stderr)
    cfg = common.load_config(a.config)
    conn = intel_db.connect(a.db)
    try:
        d = build_memo(conn, a.niche, cfg, a.provider, a.ltv, a.margin, a.reports_dir)
        print(json.dumps({"niche": a.niche, "verdict": d["score"]["verdict"], "total": d["score"]["total"], **d["paths"]},
                         ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
