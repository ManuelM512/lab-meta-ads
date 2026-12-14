#!/usr/bin/env python3
"""Validation scorecard (Build 08): pre-registro, gates, posterior Beta-Binomial, decision y aprendizaje.

API publica:
    default_kill_criteria(cfg) -> list[dict]
    plan_experiment(conn, niche_slug, cfg, offer_candidate_id=None, hypothesis=None, budget_cap_usd=None) -> int
    update_kill_criteria(conn, experiment_id, criteria) -> None   (ValueError si ya hay metricas)
    plan_requirements(cfg, budget_cap_usd=None) -> list[str]
    evaluate(conn, experiment_id, metrics, cfg) -> dict
    metrics_from_judge(path) -> dict
    write_scorecard_report(conn, experiment_id, result=None, reports_dir=None) -> Path
    list_experiments(conn, niche_slug) -> list[dict]
    extend_budget(conn, experiment_id, new_cap_usd, reason) -> dict   (solo sube el tope; deja rastro budget_extensions)

Formato de criterio de muerte: {"metric", "op": "<"|">", "value", "n_metric", "min_n"} = matar si
``metric op value`` una vez que ``n_metric >= min_n``.
status: PLANIFICADO -> EN_CURSO (evaluado sin decision terminal) -> CERRADO (decision terminal).
decision: CONSTRUIR | ITERAR_ANUNCIO | ITERAR_FUNNEL | ITERAR_OFERTA | MATAR | SEGUIR_MIDIENDO.

Tope de gasto: MATAR queda reservado a un gate G1-G3 en FALLA o a un criterio de muerte disparado. Al alcanzar el tope
sin FALLA el resultado es SEGUIR_MIDIENDO con ``budget_exhausted: True`` (G1+G2 pasan y G3 sin muestra: senales
positivas, estimacion puntual no concluyente; si falta evidencia en G1/G2: el presupuesto no alcanzo para medir).
El tope solo se amplia con ``extend_budget``; los criterios de muerte pre-registrados (incluido el de preventas atado
a ``spend_usd``) se siguen evaluando contra el tope ORIGINAL.

metrics.margin_pct es una fraccion 0-1 (valores 1-100 se normalizan con warning; fuera de (0,100] -> ValueError).

Estadistica: posterior Beta(a0 + exitos, b0 + fracasos), prior debil Beta(1,1) (configurable con
``prior_alpha`` / ``prior_beta``). P(tasa >= umbral) y cuantiles por beta incompleta regularizada
(fraccion continua, math.lgamma); determinista, sin aleatoriedad.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import intel_db  # noqa: E402
import info_stats  # noqa: E402

PASA, FALLA, SIN, NO_APLICA = "PASA", "FALLA", "SIN_EVIDENCIA", "NO_APLICA"
CANON_METRICS = {"ctr_pct", "hook_rate_pct", "quiz_completion_pct", "deposit_rate_pct", "presales", "cpa_usd", "ltv_cpa"}
N_METRICS = {"impressions", "clicks", "landing_views", "quiz_starts", "spend_usd"}
METRIC_KEYS = [
    "spend_usd", "impressions", "clicks", "video_3s_plays", "landing_views", "quiz_starts", "quiz_completions",
    "qualified_leads", "deposits", "presales", "revenue_usd", "interviews", "ltv_usd", "margin_pct",
]
# numerador que evita matar con 0-2 conversiones (principio 6); ctr/hook solo dependen del tamano de muestra
KILL_NUMERATOR = {"quiz_completion_pct": "quiz_completions", "deposit_rate_pct": "deposits",
                  "cpa_usd": "presales", "ltv_cpa": "presales"}
MIN_CONVERSIONS = 3  # 0-2 conversiones => SIN_EVIDENCIA


# --------------------------------------------------------------------------- estadistica

def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            break
    return h


def beta_cdf(x: float, a: float, b: float) -> float:
    """Beta incompleta regularizada I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def beta_quantile(p: float, a: float, b: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def posterior(successes: int, trials: int, threshold: float, cfg: dict[str, Any]) -> dict[str, Any]:
    """Posterior Beta sobre la tasa. ``threshold`` en fraccion (0-1)."""
    a0 = float(cfg.get("prior_alpha", 1.0))
    b0 = float(cfg.get("prior_beta", 1.0))
    a = a0 + successes
    b = b0 + max(trials - successes, 0)
    return {
        "alpha": a, "beta": b,
        "p_ge_threshold": 1.0 - beta_cdf(threshold, a, b),
        "ci90": [beta_quantile(0.05, a, b), beta_quantile(0.95, a, b)],
        "mean": a / (a + b),
    }


# --------------------------------------------------------------------------- pre-registro

def _budget_cap(cfg: dict[str, Any], override: float | None = None) -> float:
    if override is not None:
        return float(override)
    tb = cfg.get("test_budget_usd", [100, 300])
    if isinstance(tb, (list, tuple)) and tb:
        return float(max(tb))
    return float(tb)


def default_kill_criteria(cfg: dict[str, Any], budget_cap_usd: float | None = None) -> list[dict[str, Any]]:
    """Criterios de muerte desde config. Los factores (``kill_factor``) son configurables."""
    f = float(cfg.get("kill_factor", 0.5))
    fd = float(cfg.get("kill_factor_deposit", 0.25))
    min_imp = int(cfg.get("min_impressions_decide", 5000))
    min_clicks = int(cfg.get("min_clicks_decide", 100))
    cap = _budget_cap(cfg, budget_cap_usd)
    r = lambda v: round(float(v), 4)  # noqa: E731
    return [
        {"metric": "ctr_pct", "op": "<", "value": r(cfg.get("ctr_min_pct", 1.2) * f), "n_metric": "impressions", "min_n": min_imp},
        {"metric": "hook_rate_pct", "op": "<", "value": r(cfg.get("hook_rate_min_pct", 25) * f), "n_metric": "impressions", "min_n": min_imp},
        {"metric": "quiz_completion_pct", "op": "<", "value": r(cfg.get("quiz_completion_min_pct", 20) * f), "n_metric": "quiz_starts",
         "min_n": int(cfg.get("min_quiz_starts_decide", 50))},
        {"metric": "deposit_rate_pct", "op": "<", "value": r(cfg.get("deposit_rate_min_pct", 5) * fd), "n_metric": "clicks", "min_n": min_clicks * 3},
        {"metric": "presales", "op": "<", "value": cfg.get("min_presales", 2), "n_metric": "spend_usd", "min_n": cap},
        {"metric": "ltv_cpa", "op": "<", "value": r(cfg.get("ltv_cpa_min", 3) * f), "n_metric": "spend_usd", "min_n": r(cap / 2)},
    ]


def plan_experiment(conn, niche_slug: str, cfg: dict[str, Any], offer_candidate_id: int | None = None,
                    hypothesis: str | None = None, budget_cap_usd: float | None = None,
                    profile: str = "b2b", funnel_type: str = "quiz") -> int:
    slug = common.slugify(niche_slug)
    cap = _budget_cap(cfg, budget_cap_usd)
    criteria = default_kill_criteria(cfg, cap)
    cur = conn.execute(
        "INSERT INTO experiments(niche_slug, offer_candidate_id, hypothesis, variable, control, metric_primary,"
        " kill_criteria_json, budget_cap_usd, status, profile, funnel_type) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (slug, offer_candidate_id, hypothesis or f"Existe demanda pagable en {slug} con la oferta propuesta",
         "oferta+anuncio", None, cfg.get("metric_primary", "deposit_rate_pct"),
         json.dumps(criteria, ensure_ascii=False), cap, "PLANIFICADO", profile, funnel_type),
    )
    conn.commit()
    return int(cur.lastrowid)


def _load_post(raw: Any) -> dict[str, Any]:
    try:
        v = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def extend_budget(conn, experiment_id: int, new_cap_usd: float, reason: str) -> dict[str, Any]:
    """Sube el tope de gasto sin tocar los criterios de muerte pre-registrados.

    Deja rastro en ``posterior_json['budget_extensions']`` (fecha, anterior, nuevo, motivo) y conserva
    ``original_budget_cap_usd``. Solo puede subir el tope; un experimento CERRADO no se amplia.
    """
    row = conn.execute("SELECT status, budget_cap_usd, posterior_json FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    if row["status"] == "CERRADO":
        raise ValueError(f"el experimento {experiment_id} esta CERRADO: no se amplia el tope")
    if not str(reason or "").strip():
        raise ValueError("extend_budget requiere un motivo explicito")
    try:
        new_cap = float(new_cap_usd)
    except (TypeError, ValueError):
        raise ValueError(f"tope invalido: {new_cap_usd!r}") from None
    old = float(row["budget_cap_usd"] or 0)
    if not new_cap > old:
        raise ValueError(f"el tope solo puede subir (actual USD {old:.0f}, pedido USD {new_cap:.0f})")
    post = _load_post(row["posterior_json"])
    post.setdefault("original_budget_cap_usd", old)
    ext = list(post.get("budget_extensions") or [])
    ext.append({"at": common.now_iso(), "from_usd": old, "to_usd": new_cap, "reason": str(reason).strip()})
    post["budget_extensions"] = ext
    conn.execute("UPDATE experiments SET budget_cap_usd=?, posterior_json=? WHERE id=?",
                 (new_cap, json.dumps(post, ensure_ascii=False), experiment_id))
    conn.commit()
    return {"experiment_id": experiment_id, "budget_cap_usd": new_cap, "original_budget_cap_usd": post["original_budget_cap_usd"],
            "budget_extensions": ext}


def _validate_criteria(criteria: Any) -> list[dict[str, Any]]:
    if not isinstance(criteria, list) or not criteria:
        raise ValueError("kill_criteria debe ser una lista no vacia")
    out = []
    for c in criteria:
        if not isinstance(c, dict) or c.get("metric") not in CANON_METRICS or c.get("op") not in ("<", ">") \
                or c.get("n_metric") not in N_METRICS or not isinstance(c.get("value"), (int, float)) \
                or not isinstance(c.get("min_n"), (int, float)):
            raise ValueError(f"criterio invalido: {c!r}")
        out.append({k: c[k] for k in ("metric", "op", "value", "n_metric", "min_n")})
    return out


def update_kill_criteria(conn, experiment_id: int, criteria: list[dict[str, Any]]) -> None:
    """Solo antes de la primera evaluacion: despues el pre-registro es inmutable."""
    row = conn.execute("SELECT metrics_json, status FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    if row["metrics_json"] or row["status"] != "PLANIFICADO":
        raise ValueError("los criterios de muerte no se pueden editar una vez que el experimento tiene metricas")
    conn.execute("UPDATE experiments SET kill_criteria_json=? WHERE id=?",
                 (json.dumps(_validate_criteria(criteria), ensure_ascii=False), experiment_id))
    conn.commit()


def plan_requirements(cfg: dict[str, Any], budget_cap_usd: float | None = None, funnel_type: str | None = None) -> list[str]:
    cpc = float(cfg.get("assumed_cpc_usd", 0.5))
    min_clicks = int(cfg.get("min_clicks_decide", 100))
    min_imp = int(cfg.get("min_impressions_decide", 5000))
    ctr = float(cfg.get("ctr_min_pct", 1.2))
    qs = int(cfg.get("min_quiz_starts_decide", 50))
    qc = float(cfg.get("quiz_completion_min_pct", 20))
    dep = float(cfg.get("deposit_rate_min_pct", 5))
    cap = _budget_cap(cfg, budget_cap_usd)
    clicks_att = math.ceil(min_imp * ctr / 100)
    clicks_quiz = math.ceil(qs / 0.6)  # supuesto: 60 % de clics inicia el quiz
    clicks_dep = max(min_clicks, math.ceil(MIN_CONVERSIONS / (dep / 100)))
    no_quiz = funnel_type == "checkout_directo"
    lines = [
        f"G1 atencion (hook/CTR): {min_imp} impresiones (~{clicks_att} clics, ~USD {clicks_att * cpc:.0f} con CPC supuesto USD {cpc}).",
        f"G2 quiz (finalizacion >= {qc}%): {qs} inicios (~{clicks_quiz} clics, ~USD {clicks_quiz * cpc:.0f}).",
        f"G2 deposito (>= {dep}%): minimo {min_clicks} clics (~USD {min_clicks * cpc:.0f}); para ver >= {MIN_CONVERSIONS} depositos al umbral: ~{clicks_dep} clics (~USD {clicks_dep * cpc:.0f}).",
        f"G3 economia: >= {MIN_CONVERSIONS} preventas para calcular CPA; tope de gasto USD {cap:.0f}.",
        f"G4 cualitativo: {int(cfg.get('min_interviews', 5))} entrevistas.",
    ]
    if no_quiz:
        lines = [x for x in lines if not x.startswith("G2 quiz")]
    return lines


# --------------------------------------------------------------------------- evaluacion

def _num(metrics: dict[str, Any], key: str) -> float | None:
    v = metrics.get(key)
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def derived_metrics(m: dict[str, Any]) -> dict[str, float | None]:
    """Metricas canonicas calculadas; None cuando falta alguna entrada (ausente != cero)."""
    def pct(num: str, den: str) -> float | None:
        n, d = _num(m, num), _num(m, den)
        return None if n is None or d is None or d <= 0 or n > d else 100.0 * n / d  # n > d: dato inconsistente

    spend, pre = _num(m, "spend_usd"), _num(m, "presales")
    cpa = spend / pre if spend is not None and pre and pre > 0 else None
    ltv = _num(m, "ltv_usd")
    ltv_cpa = ltv / cpa if ltv is not None and cpa else None
    lv = _num(m, "landing_views")
    dep_den = "landing_views" if lv is not None and lv > 0 else "clicks"
    return {
        "ctr_pct": pct("clicks", "impressions"),
        "hook_rate_pct": pct("video_3s_plays", "impressions"),
        "quiz_completion_pct": pct("quiz_completions", "quiz_starts"),
        "deposit_rate_pct": pct("deposits", dep_den),
        "presales": pre,
        "cpa_usd": cpa,
        "ltv_cpa": ltv_cpa,
    }


def _rate_gate(name: str, label: str, succ: float | None, trials: float | None, thr_pct: float, min_trials: float,
               cfg: dict[str, Any], need_conv: bool) -> dict[str, Any]:
    g: dict[str, Any] = {"gate": name, "label": label, "threshold": thr_pct, "observed": None, "p_ge_threshold": None,
                         "ci90": None, "n": int(trials) if trials is not None else None, "min_n": min_trials,
                         "conversions": int(succ) if succ is not None else None, "status": SIN}
    if succ is None or trials is None or trials <= 0:
        g["reason"] = "sin datos"
        return g
    if succ > trials:
        g["reason"] = f"dato inconsistente ({int(succ)} > {int(trials)}): tasa > 100 %, no confiable"
        g["inconsistent"] = True
        return g
    g["observed"] = 100.0 * succ / trials
    post = posterior(int(succ), int(trials), thr_pct / 100.0, cfg)
    g["p_ge_threshold"] = post["p_ge_threshold"]
    g["ci90"] = [100 * post["ci90"][0], 100 * post["ci90"][1]]
    if trials < min_trials:
        g["reason"] = f"muestra {int(trials)} < minimo {int(min_trials)}"
        return g
    pass_p, fail_p = float(cfg.get("pass_prob", 0.8)), float(cfg.get("fail_prob", 0.1))
    if need_conv and succ < MIN_CONVERSIONS and g["observed"] < thr_pct and g["p_ge_threshold"] > fail_p:
        g["reason"] = f"solo {int(succ)} conversiones (< {MIN_CONVERSIONS})"
        return g
    if g["p_ge_threshold"] >= pass_p:
        g["status"] = PASA
    elif g["p_ge_threshold"] <= fail_p:
        g["status"] = FALLA
    else:
        g["reason"] = "posterior ambiguo"
    return g


def _level(n: float | None, cfg: dict[str, Any]) -> str:
    base = float(cfg.get("min_clicks_decide", 100))
    if n is None or n < base:
        return "baja"
    return "alta" if n >= 5 * base else "media"


def _check_criteria(criteria: list[dict[str, Any]], m: dict[str, Any], d: dict[str, Any]) -> list[dict[str, Any]]:
    fired = []
    for c in criteria:
        val = d.get(c["metric"])
        n = _num(m, c["n_metric"])
        if val is None or n is None or n < c["min_n"]:
            continue
        num_key = KILL_NUMERATOR.get(c["metric"])
        if num_key:
            conv = _num(m, num_key)
            if conv is None or conv < MIN_CONVERSIONS:
                continue
        hit = val < c["value"] if c["op"] == "<" else val > c["value"]
        if hit:
            fired.append({**c, "observed": val})
    return fired


def evaluate(conn, experiment_id: int, metrics: dict[str, Any], cfg: dict[str, Any], force: bool = False) -> dict[str, Any]:
    """Evalua un experimento. Uno CERRADO no se reevalua salvo ``force=True`` (queda ``reopened_at`` en posterior_json)."""
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    keys = row.keys()
    if (row["profile"] if "profile" in keys else "b2b") == "infoproducto":
        try:
            from info_scorecard import evaluate_info  # import perezoso: modulo de la Fase M10
        except ModuleNotFoundError as exc:
            if exc.name != "info_scorecard":
                raise
            raise ValueError("el experimento tiene profile='infoproducto' pero el modulo info_scorecard no esta disponible "
                             "(evaluate_info pendiente de implementar)") from None
        return evaluate_info(conn, experiment_id, metrics, cfg, force)
    funnel_type = (row["funnel_type"] if "funnel_type" in keys else None) or "quiz"
    no_quiz = funnel_type == "checkout_directo"
    reopened = row["status"] == "CERRADO"
    if reopened and not force:
        raise ValueError(f"el experimento {experiment_id} esta CERRADO ({row['decision']}): el pre-registro no se reescribe; "
                         "usar force=True / --force para reabrirlo explicitamente")
    m = {k: metrics[k] for k in METRIC_KEYS if metrics.get(k) is not None}
    warnings: list[str] = []
    if "margin_pct" in m:
        mv = _num(m, "margin_pct")
        if mv is None or not (0 < mv <= 100):
            raise ValueError(f"margin_pct fuera de rango (se espera fraccion 0-1): {m['margin_pct']!r}")
        if mv > 1:
            warnings.append(f"margin_pct={mv:g} > 1: se interpreto como porcentaje y se normalizo a {mv / 100:g} (usar fraccion 0-1)")
            m["margin_pct"] = mv / 100.0
    d = derived_metrics(m)
    criteria = json.loads(row["kill_criteria_json"] or "[]")
    if no_quiz:
        criteria = [c for c in criteria if c.get("metric") != "quiz_completion_pct"]
    cap = float(row["budget_cap_usd"] or _budget_cap(cfg))
    spend = _num(m, "spend_usd")
    min_imp = float(cfg.get("min_impressions_decide", 5000))
    min_clicks = float(cfg.get("min_clicks_decide", 100))

    # G0 informativo
    s = conn.execute("SELECT verdict, total, gates_json, scored_at FROM niche_scores WHERE niche_slug=? "
                     "ORDER BY id DESC LIMIT 1", (row["niche_slug"],)).fetchone()
    g0: dict[str, Any] = {"gate": "G0", "label": "Inteligencia de nicho (informativo)", "threshold": "ATACAR", "observed": None,
                          "p_ge_threshold": None, "ci90": None, "n": None, "status": SIN}
    if s is not None:
        g0["observed"] = f"{s['verdict']} ({s['total']})"
        g0["status"] = PASA if s["verdict"] == "ATACAR" else FALLA if s["verdict"] == "DESCARTAR" else SIN
        try:
            g0["niche_gates"] = json.loads(s["gates_json"] or "null")
        except ValueError:
            g0["niche_gates"] = None
    else:
        g0["reason"] = "sin niche_scores"

    imp, clk = _num(m, "impressions"), _num(m, "clicks")
    is_video = _num(m, "video_3s_plays") is not None or str(metrics.get("format") or "").lower() == "video"
    g1a = _rate_gate("G1a", "Hook rate (3s / impresiones)", _num(m, "video_3s_plays"), imp, float(cfg.get("hook_rate_min_pct", 25)), min_imp, cfg, False)
    if not is_video:
        g1a.update({"status": NO_APLICA, "reason": "sin video (sin video_3s_plays): G1 se decide por CTR"})
    g1b = _rate_gate("G1b", "CTR (clics / impresiones)", clk, imp, float(cfg.get("ctr_min_pct", 1.2)), min_imp, cfg, False)
    lv = _num(m, "landing_views")
    dep_den = lv if lv is not None and lv > 0 else clk
    for gname, gx in (("G1a", g1a), ("G1b", g1b)):
        if gx.get("inconsistent"):
            warnings.append(f"{gname}: {gx['reason']}")
    g2a = _rate_gate("G2a", "Finalizacion de quiz", _num(m, "quiz_completions"), _num(m, "quiz_starts"),
                     float(cfg.get("quiz_completion_min_pct", 20)), float(cfg.get("min_quiz_starts_decide", 50)), cfg, True)
    if no_quiz:
        g2a.update({"status": NO_APLICA, "reason": "funnel_type=checkout_directo: sin quiz"})
    g2b = _rate_gate("G2b", "Deposito / waitlist", _num(m, "deposits"), dep_den,
                     float(cfg.get("deposit_rate_min_pct", 5)), min_clicks, cfg, True)
    pre = _num(m, "presales")
    min_pre = float(cfg.get("min_presales", 2))
    g2c: dict[str, Any] = {"gate": "G2c", "label": "Preventas", "threshold": min_pre, "observed": pre, "p_ge_threshold": None,
                           "ci90": None, "n": None, "status": SIN}
    if pre is not None and pre >= min_pre:
        g2c["status"] = PASA
    elif pre is not None and spend is not None and spend >= cap:
        g2c["status"] = FALLA
    else:
        g2c["reason"] = "sin datos" if pre is None else "faltan preventas; queda presupuesto"
    # G3
    ltv, margin = _num(m, "ltv_usd"), _num(m, "margin_pct")
    cpa = d["cpa_usd"]
    ltv_min = float(cfg.get("ltv_cpa_min", 3))
    cpa_max = ltv * margin / 3.0 if ltv is not None and margin is not None else None
    enough = pre is not None and pre >= MIN_CONVERSIONS
    g3a: dict[str, Any] = {"gate": "G3a", "label": "CPA <= LTV x margen / 3", "threshold": cpa_max, "observed": cpa, "p_ge_threshold": None,
                           "ci90": None, "n": int(pre) if pre is not None else None, "status": SIN}
    if cpa is not None and cpa_max is not None and enough and spend is not None:
        cp = info_stats.cpa_posterior(pre, spend)
        p_ok = float(cp["p_le"](cpa_max))
        g3a["p_ge_threshold"] = p_ok  # P(CPA <= cpa_max)
        g3a["ci90"] = [float(x) for x in cp["ci90"]]
        if p_ok >= float(cfg.get("cpa_pass_prob", cfg.get("pass_prob", 0.8))):
            g3a["status"] = PASA
        elif p_ok <= float(cfg.get("cpa_fail_prob", cfg.get("fail_prob", 0.1))):
            g3a["status"] = FALLA
        else:
            g3a["reason"] = f"P(CPA <= max) = {p_ok:.2f}: estimacion puntual con pocas preventas, posterior ambiguo"
    else:
        g3a["reason"] = "faltan LTV/margen" if cpa_max is None else f"menos de {MIN_CONVERSIONS} preventas"
    g3b: dict[str, Any] = {"gate": "G3b", "label": "LTV / CPA", "threshold": ltv_min, "observed": d["ltv_cpa"], "p_ge_threshold": None,
                           "ci90": None, "n": int(pre) if pre is not None else None, "status": SIN}
    if d["ltv_cpa"] is not None and enough:
        g3b["status"] = PASA if d["ltv_cpa"] >= ltv_min else FALLA
    else:
        g3b["reason"] = f"menos de {MIN_CONVERSIONS} preventas o sin LTV"
    iv = _num(m, "interviews")
    min_iv = float(cfg.get("min_interviews", 5))
    g4 = {"gate": "G4", "label": "Entrevistas (informativo)", "threshold": min_iv, "observed": iv, "p_ge_threshold": None, "ci90": None,
          "n": int(iv) if iv is not None else None, "status": PASA if iv is not None and iv >= min_iv else SIN}

    for gx in (g2a, g2b):
        if gx.get("inconsistent"):
            warnings.append(f"{gx['gate']}: {gx['reason']}")
    groups = {
        "G0": [g0], "G1": [g1a, g1b], "G2": [g2a, g2b, g2c], "G3": [g3a, g3b], "G4": [g4],
    }

    def agg(gs: list[dict[str, Any]]) -> str:
        st = [g["status"] for g in gs if g["status"] != NO_APLICA]
        if FALLA in st:
            return FALLA
        return PASA if st and all(s_ == PASA for s_ in st) else SIN

    stage = {k: agg(v) for k, v in groups.items()}
    fired = _check_criteria(criteria, m, d)
    capped = spend is not None and spend >= cap
    budget_exhausted = False

    if fired:
        decision, why = "MATAR", "criterio de muerte"
    elif stage["G1"] == PASA and stage["G2"] == PASA and stage["G3"] == PASA:
        decision, why = "CONSTRUIR", "G1-G3 pasan"
    elif capped:
        bad_cap = [g for g in (g1a, g1b, g2a, g2b, g2c, g3a, g3b) if g["status"] == FALLA]
        if bad_cap:
            decision, why = "MATAR", "tope de gasto alcanzado con gate en FALLA"
        elif stage["G1"] == PASA and stage["G2"] == PASA:
            decision, why = "SEGUIR_MIDIENDO", "tope alcanzado con senales positivas; G3 sin muestra"
            budget_exhausted = True
        else:
            decision, why = "SEGUIR_MIDIENDO", "tope alcanzado: el presupuesto no alcanzo para medir"
            budget_exhausted = True
    elif stage["G1"] == FALLA:
        decision, why = "ITERAR_ANUNCIO", "G1 falla"
    elif stage["G1"] == PASA and stage["G2"] == FALLA:
        decision, why = "ITERAR_FUNNEL", "G1 pasa y G2 falla"
    elif stage["G3"] == FALLA:
        decision, why = "ITERAR_OFERTA", "G3 falla"
    else:
        decision, why = "SEGUIR_MIDIENDO", "falta evidencia y queda presupuesto"

    next_action = {
        "CONSTRUIR": "Construir el producto minimo y escalar el gasto de forma gradual manteniendo los criterios.",
        "MATAR": "Detener el gasto y archivar el nicho/oferta; registrar el aprendizaje antes de otro experimento.",
        "ITERAR_ANUNCIO": "Cambiar concepto/hook del anuncio (nuevo angulo, no otra variante) y repetir la prueba.",
        "ITERAR_FUNNEL": "Mantener el anuncio y rehacer quiz/landing/oferta de deposito; repetir la prueba del funnel.",
        "ITERAR_OFERTA": "Rehacer precio, garantia o LTV de la oferta hasta que CPA <= LTV x margen / 3.",
        "SEGUIR_MIDIENDO": "Seguir gastando hasta la muestra minima (" + "; ".join(plan_requirements(cfg, cap, funnel_type)[:3]) + ")",
    }[decision]
    if decision == "MATAR" and capped and not fired:
        bad = [g for g in (g1a, g1b, g2a, g2b, g2c, g3a, g3b) if g["status"] == FALLA]
        if bad:
            next_action += " Gates fallidos al agotar el tope: " + ", ".join(f"{g['gate']} ({g['label']})" for g in bad) + "."
    if budget_exhausted:
        if stage["G1"] == PASA and stage["G2"] == PASA:
            est_cpa, est_ratio = d["cpa_usd"], d["ltv_cpa"]
            next_action = (f"El tope de USD {cap:.0f} se alcanzo con senales positivas (G1 y G2 pasan) pero G3 sin muestra suficiente. "
                           f"Estimacion puntual NO concluyente: CPA {_fmt(est_cpa)} USD y LTV/CPA {_fmt(est_ratio)} "
                           f"(con {int(pre) if pre is not None else 0} preventas; se exigen {MIN_CONVERSIONS}). "
                           "Para seguir hay que ampliar el tope de forma explicita (extend-budget) con un motivo.")
        else:
            miss = [g for g in (g1a, g1b, g2a, g2b, g2c) if g["status"] == SIN]
            names = ", ".join(f"{g['gate']} ({g['label']})" for g in miss) or "G1/G2"
            next_action = (f"El presupuesto no alcanzo para medir {names}: redisenar el test (mas presupuesto o un evento mas alto "
                           "en el funnel) o archivar por decision del operador.")
    elif decision == "SEGUIR_MIDIENDO":
        next_action = f"Seguir midiendo dentro del tope de USD {cap:.0f} hasta alcanzar las muestras minimas de cada gate."

    result: dict[str, Any] = {
        "experiment_id": experiment_id, "niche_slug": row["niche_slug"], "decision": decision, "reason": why,
        "status": "CERRADO" if decision in ("CONSTRUIR", "MATAR") or decision.startswith("ITERAR") else "EN_CURSO",
        "next_action": next_action, "stages": stage, "gates": [g for gs in groups.values() for g in gs],
        "derived": d, "metrics": m, "kill_criteria": criteria, "fired_criteria": fired,
        "budget_cap_usd": cap, "budget_capped": bool(capped), "budget_exhausted": budget_exhausted, "warnings": warnings,
        "profile": "b2b", "funnel_type": funnel_type,
    }
    terminal = result["status"] == "CERRADO"
    prev_post = _load_post(row["posterior_json"])
    post_extra: dict[str, Any] = {"gates": result["gates"], "stages": stage, "derived": d}
    for k in ("budget_extensions", "original_budget_cap_usd", "retargets"):
        if k in prev_post:
            post_extra[k] = prev_post[k]
    result["budget_extensions"] = prev_post.get("budget_extensions", [])
    if reopened:
        post_extra["reopened_at"] = common.now_iso()
        result["reopened"] = True
        warnings.append("experimento CERRADO reabierto con force: el pre-registro original se reevaluo")
    learning = _learning(result, cfg) if terminal else None
    result["learning"] = learning
    conn.execute("UPDATE experiments SET metrics_json=?, posterior_json=?, decision=?, status=?, started_at=COALESCE(started_at, ?),"
                 " ended_at=?, learning=? WHERE id=?",
                 (json.dumps(m, ensure_ascii=False), json.dumps(post_extra, ensure_ascii=False),
                  decision, result["status"], common.now_iso(), common.now_iso() if terminal else None,
                  learning["rule"] if learning else None, experiment_id))
    conn.execute("DELETE FROM learnings WHERE source_experiment_id=?", (experiment_id,))
    if learning:
        conn.execute("INSERT INTO learnings(niche_slug, created_at, scope, rule, evidence_level, n, source_experiment_id) VALUES(?,?,?,?,?,?,?)",
                     (row["niche_slug"], common.now_iso(), learning["scope"], learning["rule"], learning["evidence_level"],
                      learning["n"], experiment_id))
    conn.commit()
    return result


def _fmt(v: Any, suffix: str = "") -> str:
    if v is None:
        return "n/d"
    if isinstance(v, float):
        return f"{v:.2f}{suffix}"
    return f"{v}{suffix}"


def _learning(res: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    m, d, dec = res["metrics"], res["derived"], res["decision"]
    clicks, imps = _num(m, "clicks"), _num(m, "impressions")
    n = int(clicks if clicks is not None else (imps or 0))
    gates = {g["gate"]: g for g in res["gates"]}
    slug = res["niche_slug"]
    if dec == "CONSTRUIR":
        scope = "nicho"
        rule = (f"En {slug} la oferta paso G1-G3 con n={n} clics: CTR {_fmt(d['ctr_pct'], '%')}, deposito {_fmt(d['deposit_rate_pct'], '%')},"
                f" LTV/CPA {_fmt(d['ltv_cpa'])}; construir y mantener estos umbrales.")
    elif res["fired_criteria"]:
        f = res["fired_criteria"][0]
        scope = "anuncio" if f["metric"] in ("ctr_pct", "hook_rate_pct") else "funnel" if f["metric"] in ("quiz_completion_pct", "deposit_rate_pct") else "oferta"
        rule = f"En {slug}, {f['metric']} {_fmt(f['observed'])} {f['op']} {f['value']} con {f['n_metric']}>={f['min_n']} (n={n} clics): matar este enfoque."
    elif dec == "MATAR":
        scope = "nicho"
        rule = f"En {slug} se alcanzo el tope de USD {res['budget_cap_usd']:.0f} sin pasar G1-G3 (n={n} clics, presales {_fmt(d['presales'])}): no repetir esta oferta sin cambios."
    else:
        scope = {"ITERAR_ANUNCIO": "anuncio", "ITERAR_FUNNEL": "funnel", "ITERAR_OFERTA": "oferta"}[dec]
        bad = [g for g in res["gates"] if g["status"] == FALLA and g["gate"] != "G0"]
        det = "; ".join(f"{g['gate']} {_fmt(g['observed'])} vs {_fmt(g['threshold'])}" for g in bad) or "gate fallido"
        rule = f"En {slug}, {dec}: {det} (n={n} clics)."
    _ = gates
    return {"scope": scope, "rule": rule, "n": n, "evidence_level": _level(clicks if clicks is not None else imps, cfg)}


# --------------------------------------------------------------------------- Juez

def metrics_from_judge(path: str | Path) -> dict[str, Any]:
    """Suma metricas por anuncio de la entrada/salida del Juez (``{"ads": [...]}`` o lista)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ads = data.get("ads") if isinstance(data, dict) else data
    if not isinstance(ads, list):
        ads = []
    out: dict[str, float] = {}
    alias = {"spend_usd": ("spend", "spend_usd"), "impressions": ("impressions",), "clicks": ("clicks",),
             "video_3s_plays": ("video_3s_plays",), "presales": ("purchases", "presales"), "revenue_usd": ("revenue", "revenue_usd")}
    for ad in ads:
        if not isinstance(ad, dict):
            continue
        for key, names in alias.items():
            for nm in names:
                v = ad.get(nm)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[key] = out.get(key, 0) + v
                    break
    return {k: (int(v) if float(v).is_integer() and k != "spend_usd" and k != "revenue_usd" else round(v, 2)) for k, v in out.items()}


# --------------------------------------------------------------------------- reporte

def list_experiments(conn, niche_slug: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id, niche_slug, status, decision, budget_cap_usd, metric_primary, hypothesis FROM experiments "
                        "WHERE niche_slug=? ORDER BY id", (common.slugify(niche_slug),)).fetchall()
    return [dict(r) for r in rows]


def write_scorecard_report(conn, experiment_id: int, result: dict[str, Any] | None = None, reports_dir: str | Path | None = None) -> Path:
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise KeyError(f"experimento {experiment_id} no existe")
    if result is None:
        post = json.loads(row["posterior_json"] or "{}")
        crit = json.loads(row["kill_criteria_json"] or "[]")
        result = {"decision": row["decision"] or "SIN_EVALUAR", "reason": "", "next_action": "", "gates": post.get("gates", []),
                  "kill_criteria": crit, "fired_criteria": [], "learning": None, "budget_cap_usd": row["budget_cap_usd"]}
        lr = conn.execute("SELECT scope, rule, evidence_level, n FROM learnings WHERE source_experiment_id=?", (experiment_id,)).fetchone()
        result["learning"] = dict(lr) if lr else None
    E = common.esc
    tone = {"CONSTRUIR": "teal", "MATAR": "accent"}.get(result["decision"], "warn")
    kpis = common.kpi_band([
        {"label": "Decision", "value": result["decision"], "tone": tone, "note": result.get("reason", "")},
        {"label": "Tope de gasto", "value": f"USD {float(result.get('budget_cap_usd') or 0):.0f}"},
        {"label": "Experimento", "value": f"#{experiment_id}", "note": row["niche_slug"]},
    ])
    s1 = kpis + common.note_box(result.get("next_action") or "Sin evaluar todavia.", "teal", "Proxima accion")
    for w in result.get("warnings", []):
        s1 += common.note_box(w, "warn", "Aviso")
    s1 += common.note_box("margin_pct se expresa como fraccion 0-1 (CPA max = LTV x margen / 3).", "", "Convencion")
    rows = []
    for g in result["gates"]:
        p = g.get("p_ge_threshold")
        ci = g.get("ci90")
        rows.append([f"{g['gate']} {g['label']}", _fmt(g.get("threshold")), _fmt(g.get("observed")),
                     "n/d" if p is None else f"{p:.2f}", "n/d" if not ci else f"{ci[0]:.2f} - {ci[1]:.2f}",
                     _fmt(g.get("n")), g["status"] + (f" ({g['reason']})" if g.get("reason") and g["status"] == SIN else "")])
    s2 = common.table(["Gate", "Umbral", "Observado", "P(tasa>=umbral)", "IC 90 %", "n", "Estado"], rows, numeric_cols=(1, 2, 3, 4, 5))
    fired_keys = {(c["metric"], c["op"], c["value"]) for c in result.get("fired_criteria", [])}
    krows = [[f"{c['metric']} {c['op']} {c['value']}", f"{c['n_metric']} >= {c['min_n']}",
              "DISPARADO" if (c["metric"], c["op"], c["value"]) in fired_keys else "no disparado"] for c in result.get("kill_criteria", [])]
    s3 = common.table(["Criterio (matar si)", "Cuando", "Estado"], krows)
    lr = result.get("learning")
    s4 = (common.note_box(lr["rule"], "", f"{lr['scope']} / evidencia {lr['evidence_level']} / n={lr['n']}") if lr
          else common.note_box("Sin aprendizaje: la decision todavia no es terminal.", "warn"))
    html = common.render_page(
        f"Scorecard de validacion - {row['niche_slug']}", "BUILD 08 / SCORECARD",
        "Decision pre-registrada: construir, iterar o matar, con SIN_EVIDENCIA como resultado valido.",
        [{"num": "01", "title": "Decision", "html": s1}, {"num": "02", "title": "Gates", "html": s2},
         {"num": "03", "title": "Criterios de muerte pre-registrados", "html": s3}, {"num": "04", "title": "Aprendizaje", "html": s4}],
    )
    _ = E
    return common.write_report(f"scorecard-{row['niche_slug']}", html, reports_dir)


# --------------------------------------------------------------------------- CLI

def _load_json_file(p: str) -> dict[str, Any]:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validation scorecard (Build 08)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "evaluate", "list"):
        p = sub.add_parser(name)
        p.add_argument("--db")
        p.add_argument("--config")
        p.add_argument("--reports-dir")
        if name in ("plan", "list"):
            p.add_argument("--niche", required=True)
        if name == "plan":
            p.add_argument("--offer-candidate", type=int)
            p.add_argument("--hypothesis")
            p.add_argument("--budget-cap", type=float)
        if name == "evaluate":
            p.add_argument("--experiment", type=int, required=True)
            p.add_argument("--metrics-json")
            p.add_argument("--judge-json")
            p.add_argument("--force", action="store_true", help="reevaluar un experimento CERRADO (deja reopened_at)")
    pe = sub.add_parser("extend-budget", help="ampliar el tope de gasto (solo sube; deja rastro)")
    pe.add_argument("--db")
    pe.add_argument("--config")
    pe.add_argument("--experiment", type=int, required=True)
    pe.add_argument("--new-cap", type=float, required=True)
    pe.add_argument("--reason", required=True)
    a = ap.parse_args(argv)
    cfg = common.load_config(a.config)
    conn = intel_db.connect(a.db)
    try:
        if a.cmd == "plan":
            eid = plan_experiment(conn, a.niche, cfg, a.offer_candidate, a.hypothesis, a.budget_cap)
            cap = conn.execute("SELECT budget_cap_usd FROM experiments WHERE id=?", (eid,)).fetchone()[0]
            print(f"Experimento {eid} PLANIFICADO (tope USD {cap:.0f}). Criterios de muerte:")
            for c in default_kill_criteria(cfg, cap):
                print(f"  matar si {c['metric']} {c['op']} {c['value']} cuando {c['n_metric']} >= {c['min_n']}")
            print("Muestra necesaria para decidir cada gate:")
            for line in plan_requirements(cfg, cap):
                print("  " + line)
        elif a.cmd == "extend-budget":
            try:
                r = extend_budget(conn, a.experiment, a.new_cap, a.reason)
            except (ValueError, KeyError) as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 1
            print(f"Tope del experimento {a.experiment}: USD {r['budget_cap_usd']:.0f} "
                  f"(original USD {r['original_budget_cap_usd']:.0f}; {len(r['budget_extensions'])} ampliacion(es)).")
        elif a.cmd == "list":
            for r in list_experiments(conn, a.niche):
                print(f"#{r['id']} {r['status']} {r['decision'] or '-'} tope={r['budget_cap_usd']}")
        else:
            metrics: dict[str, Any] = {}
            if a.judge_json:
                metrics.update(metrics_from_judge(a.judge_json))
            if a.metrics_json:
                metrics.update(_load_json_file(a.metrics_json))
            try:
                res = evaluate(conn, a.experiment, metrics, cfg, force=a.force)
            except (ValueError, KeyError) as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 1
            out = write_scorecard_report(conn, a.experiment, res, a.reports_dir)
            print(f"Decision: {res['decision']} ({res['reason']})")
            print(f"Proxima accion: {res['next_action']}")
            for f in res["fired_criteria"]:
                print(f"Criterio disparado: {f['metric']} {f['op']} {f['value']} (observado {f['observed']:.2f})")
            if res["learning"]:
                print(f"Aprendizaje: {res['learning']['rule']}")
            print(f"Reporte: {out}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
