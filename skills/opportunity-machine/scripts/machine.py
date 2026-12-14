#!/usr/bin/env python3
"""machine.py - runner de punta a punta de Build 08 (opportunity machine).

nicho -> anuncios de competidores -> landings/ofertas -> score -> memo -> ofertas + kit -> scorecard.

Comandos:
    python machine.py run --niche "<nombre>" [--slug S] [--country ES] [--language es]
        [--queries "q1" "q2" ...] [--subreddits r1 r2 ...] [--youtube "q" ...]
        [--ads-json P ...] [--radar-json P ...] [--objections-json P ...] [--teardowns-json P ...]
        [--product "que vendes y cuna"] [--price-hint N] [--ltv N] [--margin 0.7] [--close-rate 0.2] [--presale]
        [--cta-url URL] [--urgency-type deadline|capacity|price_increase --urgency-basis "..."]
        [--approved-claims claims.json] [--ignore-verdict] [--fetch-eu-reach [--eu-reach-limit N]]
        [--max-ads N] [--max-landings N] [--provider auto|none] [--stages a,b | --from-stage X]
        [--resume] [--force] [--db P] [--reports-dir D] [--data-dir D] [--config P]
        [--funnel-delay S] [--funnel-render auto|httpx|playwright]
    python machine.py status --niche S | --all
    python machine.py evaluate --niche S --metrics-json P [--experiment N] [--force]
        (sin --experiment elige el ultimo experimento NO cerrado; reevaluar uno CERRADO exige --experiment N --force)

relevance: clasifica competidores como relevantes/irrelevantes con ``relevance.classify_niche`` (import perezoso:
si el modulo no existe la etapa queda skipped). --margin acepta fraccion 0-1 o porcentaje 1-100 (con aviso).

--close-rate y --margin aceptan fraccion 0-1 o porcentaje 1-100 (con aviso); fuera de (0, 100] el comando falla.
Veredicto de score: con DESCARTAR, forge y plan quedan skipped (con el motivo) salvo --ignore-verdict. Con INVESTIGAR
(incluido insufficient_data o blocked_by_confidence) corren, pero su resumen, el reporte indice y la hypothesis del
experimento llevan una ADVERTENCIA visible con el motivo (un test de humo es una forma valida de investigar).
CTA: sin --cta-url (o con un host de ejemplo) el kit sale NO publicable ("definir --cta-url") sin bloquear forge ni plan.

Etapas (en orden): pain, spy, ingest, relevance, funnel, score, memo, forge, plan.
Estado por etapa en <data-dir>/<slug>/run_state.json: status ok|partial|skipped|blocked|error, duracion, resumen, error.
Un error en una etapa no aborta las demas (score y memo siempre corren con los datos parciales).
Exit code: 0 si ninguna etapa termino en error (partial/blocked/skipped no cuentan); 1 si alguna lo hizo; 2 por uso invalido.

Subprocess solo para spy_meta.py (exit 2 = Meta bloqueo -> etapa blocked) y radar.py. Las demas etapas
llaman a los modulos hermanos. Hooks de test explicitos: ``main(argv, hooks={"before:<etapa>": fn(conn, slug, cfg)})``
se invoca justo antes de cada etapa; ``_run_cli`` es el unico punto que lanza subprocess (se puede reemplazar).
Claves de config opcionales: spy_timeout_s (900), spy_pause_s (5), radar_timeout_s (600).
"""

from __future__ import annotations

import argparse
import json
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import funnel_spy  # noqa: E402
import info_config  # noqa: E402
import info_stages  # noqa: E402
import intel_db  # noqa: E402
import niche_score  # noqa: E402
import offer_forge  # noqa: E402
import opportunity_memo  # noqa: E402
import validation_scorecard  # noqa: E402
from common import REPO_ROOT, now_iso, slugify  # noqa: E402

STAGES = ["pain", "spy", "ingest", "relevance", "funnel", "score", "memo", "forge", "plan"]
PROFILES = ("b2b", "infoproducto")
SPY_SCRIPT = REPO_ROOT / "skills" / "ad-spy" / "scripts" / "spy_meta.py"
RADAR_SCRIPT = REPO_ROOT / "skills" / "pain-hunter" / "scripts" / "radar.py"
# Donde escriben esos scripts (no aceptan --out-dir): ver DEFAULT_DATA_DIR en cada uno.
ADS_DATA_DIR = REPO_ROOT / "ad-spy-data"
RADAR_DATA_DIR = REPO_ROOT / "pain-radar-data"

Hooks = dict[str, Callable[..., Any]]


# --------------------------------------------------------------------------- estado

def _state_path(ddir: Path) -> Path:
    return ddir / "run_state.json"


def _load_state(ddir: Path, slug: str) -> dict[str, Any]:
    p = _state_path(ddir)
    if p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(st, dict):
                st.setdefault("stages", {})
                return st
        except (OSError, ValueError):
            pass
    return {"slug": slug, "created_at": now_iso(), "stages": {}}


def _save_state(ddir: Path, state: dict[str, Any]) -> None:
    """Escritura atomica: temporal unico en el mismo directorio + os.replace con reintento corto (Windows/antivirus)."""
    ddir.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now_iso()
    fd, tmp_name = tempfile.mkstemp(prefix="run_state.", suffix=".tmp", dir=str(ddir))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(state, ensure_ascii=False, indent=2, default=str))
        for attempt in range(6):
            try:
                os.replace(tmp, _state_path(ddir))
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _run_cli(cmd: list[str], timeout_s: int) -> tuple[int, str]:
    """Unico punto de subprocess. Devuelve (returncode, salida combinada). TimeoutExpired -> (124, ...)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout_s, cwd=str(REPO_ROOT), check=False)
    except subprocess.TimeoutExpired:
        return 124, f"timeout tras {timeout_s}s"
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


class Ctx:
    def __init__(self, args: argparse.Namespace, cfg: dict[str, Any], conn: Any, slug: str, ddir: Path,
                 reports_dir: Path, state: dict[str, Any]) -> None:
        self.args, self.cfg, self.conn, self.slug = args, cfg, conn, slug
        self.ddir, self.reports_dir, self.state = ddir, reports_dir, state
        self.info_cfg: dict[str, Any] = {}  # solo con --profile infoproducto (infoproduct.config.json)

    def stage_data(self, name: str) -> dict[str, Any]:
        return (self.state["stages"].get(name) or {}).get("data") or {}

    def provider(self) -> str:
        return self.args.provider


def _profile_stages(profile: str | None) -> list[str]:
    return list(info_stages.INFO_STAGES) if profile == "infoproducto" else list(STAGES)


def stage_info_module(c: Ctx, name: str) -> dict[str, Any]:
    """Despacho de una etapa nueva del perfil infoproducto a ``run_stage(ctx)`` de su modulo (import perezoso)."""
    mod = info_stages.resolve(name)
    if mod is None:
        return {"status": "skipped", "summary": f"módulo {info_stages.STAGE_MODULES[name]} no disponible"}
    res = mod.run_stage(c) or {}
    return {"status": res.get("status", "ok"), "summary": res.get("summary", ""), "data": res.get("data") or {}}


def _paths(values: list[str] | None) -> list[Path]:
    return [Path(v) for v in (values or [])]


# --------------------------------------------------------------------------- etapas

def stage_pain(c: Ctx) -> dict[str, Any]:
    subs = [s.strip().removeprefix("r/") for raw in (c.args.subreddits or []) for s in raw.split(",") if s.strip()]
    if not subs:
        return {"status": "skipped", "summary": "sin --subreddits: no se consulta Reddit"}
    cmd = [sys.executable, str(RADAR_SCRIPT), "--industry", c.args.niche, "--subreddits", ",".join(subs), "--slug", c.slug]
    if c.args.youtube:
        cmd += ["--youtube", *c.args.youtube]
    code, out = _run_cli(cmd, int(c.cfg.get("radar_timeout_s", 600)))
    if code != 0:
        raise RuntimeError(f"radar.py termino con codigo {code}: {out[-300:]}")
    radar = RADAR_DATA_DIR / c.slug / "radar.json"
    if not radar.exists():
        raise RuntimeError(f"radar.py no produjo {radar}")
    return {"status": "ok", "summary": f"radar.json de {len(subs)} subreddits", "data": {"outputs": [str(radar)]}}


def stage_spy(c: Ctx) -> dict[str, Any]:
    queries = [q for q in (c.args.queries or []) if q.strip()]
    if not queries:
        return {"status": "skipped", "summary": "sin --queries: no se consulta Meta Ad Library"}
    outputs: list[str] = []
    blocked: list[str] = []
    failed: list[str] = []
    pause = float(c.cfg.get("spy_pause_s", 5))
    for i, q in enumerate(queries):
        if i and pause > 0:
            time.sleep(pause)
        sslug = slugify(f"{c.slug}-{q}")
        cmd = [sys.executable, str(SPY_SCRIPT), "--query", q, "--country", c.args.country.upper(),
               "--max-ads", str(c.args.max_ads), "--slug", sslug, "--no-html", "--no-images"]
        if getattr(c.args, "fetch_eu_reach", False):
            cmd.append("--fetch-eu-reach")
            if getattr(c.args, "eu_reach_limit", None) is not None:
                cmd += ["--eu-reach-limit", str(c.args.eu_reach_limit)]
        code, out = _run_cli(cmd, int(c.cfg.get("spy_timeout_s", 900)))
        if code == 2:
            blocked.append(q)
            break  # Meta bloqueo: insistir con mas consultas no ayuda
        if code != 0:
            failed.append(f"{q}: codigo {code}: {out[-200:]}")
            continue
        ads = ADS_DATA_DIR / sslug / "ads.json"
        if ads.exists():
            outputs.append(str(ads))
        else:
            failed.append(f"{q}: spy_meta.py no produjo {ads}")
    data = {"outputs": outputs, "blocked_queries": blocked, "failed_queries": failed, "queries": len(queries)}
    if failed and not outputs and not blocked:
        raise RuntimeError("; ".join(failed))
    if blocked:
        return {"status": "blocked", "data": data,
                "summary": f"Meta bloqueo la consulta '{blocked[0]}' (exit 2); {len(outputs)} de {len(queries)} consultas con datos"
                           + (f"; {len(failed)} fallaron" if failed else "")}
    if failed:
        return {"status": "partial", "data": data,
                "summary": f"{len(outputs)} de {len(queries)} consultas capturadas; fallaron {len(failed)}: {failed[0][:160]}"}
    return {"status": "ok", "data": data, "summary": f"{len(outputs)} consultas capturadas"}


def _gather_sources(c: Ctx) -> dict[str, list[Path]]:
    ads = _paths(c.stage_data("spy").get("outputs")) + _paths(c.args.ads_json)
    radar = _paths(c.stage_data("pain").get("outputs")) + _paths(c.args.radar_json)
    teardowns = _paths(c.args.teardowns_json)
    objections = _paths(c.args.objections_json)
    # vecinos opcionales (no son error si no existen)
    neighbors_t = [p.parent / "teardowns.json" for p in ads] + [c.ddir / "teardowns.json"]
    neighbors_o = [c.ddir / "objections.json", ADS_DATA_DIR / f"objections-{c.slug}" / "objections.json"]
    out: dict[str, list[Path]] = {}
    for key, lst, neigh in (("ads", ads, []), ("teardowns", teardowns, neighbors_t), ("objections", objections, neighbors_o),
                            ("radar", radar, [])):
        seen: set[str] = set()
        res: list[Path] = []
        for p in lst + [n for n in neigh if n.exists()]:
            k = str(p.resolve())
            if k not in seen:
                seen.add(k)
                res.append(p)
        out[key] = res
    return out


def stage_ingest(c: Ctx) -> dict[str, Any]:
    intel_db.upsert_niche(c.conn, c.slug, c.args.niche, c.args.country.upper() if c.args.country else None, c.args.language)
    src = _gather_sources(c)
    if not any(src.values()):
        return {"status": "skipped", "summary": "sin fuentes para ingerir (ni etapas previas ni --ads-json/--radar-json/...)"}
    fns = {"ads": intel_db.ingest_ads_json, "teardowns": intel_db.ingest_teardowns_json,
           "objections": intel_db.ingest_objections_json, "radar": intel_db.ingest_radar_json}
    totals: dict[str, Any] = {}
    errors: list[str] = []
    for kind in ("ads", "teardowns", "objections", "radar"):
        for p in src[kind]:
            try:
                res = fns[kind](c.conn, c.slug, p)
                for k, v in res.items():
                    if isinstance(v, list):
                        totals[k] = (totals.get(k) or []) + v
                    else:
                        totals[k] = totals.get(k, 0) + v
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{kind} {p}: {type(exc).__name__}: {exc}")
    counts = intel_db.niche_summary(c.conn, c.slug)["counts"]
    if errors:
        raise RuntimeError("; ".join(errors))
    return {"status": "ok", "data": {"ingested": totals, "counts": counts},
            "summary": f"{counts['ads']} anuncios, {counts['competitors']} anunciantes, {counts['landings']} landings, "
                       f"{counts['pains']} dolores, {counts['objections']} objeciones, {counts['ad_teardowns']} teardowns"}


def stage_relevance(c: Ctx) -> dict[str, Any]:
    try:
        mod = importlib.import_module("relevance")
        fn = mod.classify_niche
    except Exception as exc:  # noqa: BLE001  (modulo ausente o roto: la etapa no es critica)
        return {"status": "skipped", "summary": f"modulo relevance no disponible ({type(exc).__name__}: {exc})"[:300]}
    res = fn(c.conn, c.slug, c.cfg, provider=c.provider(), product=c.args.product or None,
             queries=list(c.args.queries or [])) or {}
    data = {k: res.get(k) for k in ("relevant", "irrelevant", "unknown", "source")}
    return {"status": "ok", "data": data,
            "summary": f"{data['relevant'] or 0} relevantes, {data['irrelevant'] or 0} irrelevantes, "
                       f"{data['unknown'] or 0} sin clasificar (fuente: {data['source'] or 'n/d'})"}


def stage_funnel(c: Ctx) -> dict[str, Any]:
    n = c.conn.execute("SELECT COUNT(*) FROM landings WHERE niche_slug=?", (c.slug,)).fetchone()[0]
    if not n:
        return {"status": "skipped", "summary": "sin landings en intel.db (ingestar anuncios con link_url primero)"}
    cfg = dict(c.cfg)
    cfg["funnel_data_dir"] = str(c.ddir)
    summ = funnel_spy.spy_niche(c.conn, c.slug, cfg, max_landings=c.args.max_landings, provider=c.provider(),
                                render=c.args.funnel_render, delay_s=c.args.funnel_delay)
    report = funnel_spy.write_funnel_report(c.conn, c.slug, summ, c.reports_dir)
    skipped = sum(summ["skipped"].values())
    text = (f"{summ['fetched']} capturadas, {summ['unchanged']} sin cambios, {skipped} saltadas, {summ['errors']} errores, "
            f"{summ['offers']} ofertas, {summ['changes']} cambios")
    if summ["errors"] and not (summ["fetched"] or summ["unchanged"]):
        raise RuntimeError(f"ninguna landing capturada: {text}; {summ['error_items'][:2]}")
    return {"status": "ok", "summary": text,
            "data": {"report": str(report), "fetched": summ["fetched"], "offers": summ["offers"], "errors": summ["errors"],
                     "skipped": skipped, "skipped_items": list(summ.get("skipped_items") or []),
                     "error_items": list(summ.get("error_items") or []), "destinations": summ.get("destinations") or {}}}


def stage_score(c: Ctx) -> dict[str, Any]:
    res = niche_score.score_niche(c.conn, c.slug, c.cfg, save=True)
    ranking = niche_score.rank_niches(c.conn, c.cfg)
    rp = common.write_report("ranking-nichos", niche_score.ranking_html(ranking, c.cfg), c.reports_dir)
    return {"status": "ok", "summary": f"{res['verdict']} {res['total']:.1f}/100: {res['verdict_reason']}",
            "data": {"verdict": res["verdict"], "total": res["total"], "insufficient_data": res["insufficient_data"],
                     "verdict_reason": res["verdict_reason"], "ranking_report": str(rp)}}


def stage_memo(c: Ctx) -> dict[str, Any]:
    m = opportunity_memo.build_memo(c.conn, c.slug, c.cfg, c.provider(), c.args.ltv, c.args.margin, c.reports_dir)
    jp = Path(m["paths"]["json"])
    target = c.ddir / "memo.json"
    if jp.resolve() != target.resolve():  # memo.json respeta --reports-dir; aqui se copia junto al estado
        shutil.copy2(jp, target)
    wedge = (m.get("claims") or {}).get("wedge") or []
    sc = m["score"]
    return {"status": "ok", "summary": f"memo {sc['verdict']} {sc['total']:.1f}/100 ({(m.get('claims') or {}).get('generated_by', '')})",
            "data": {"html": m["paths"]["html"], "json": str(target), "wedge": (wedge[0].get("claim") if wedge else ""),
                     "warnings": m.get("warnings", [])}}


def _verdict_info(c: Ctx) -> dict[str, Any] | None:
    """Ultimo veredicto de score del nicho en intel.db (None si todavia no hay score)."""
    row = c.conn.execute("SELECT verdict, total, config_json FROM niche_scores WHERE niche_slug=? ORDER BY id DESC LIMIT 1",
                         (c.slug,)).fetchone()
    if row is None:
        return None
    try:
        extra = json.loads(row["config_json"] or "{}")
    except ValueError:
        extra = {}
    extra = extra if isinstance(extra, dict) else {}
    reason = str(extra.get("verdict_reason") or "sin motivo registrado")
    flags = [f for f, on in (("datos insuficientes", extra.get("insufficient_data")),
                             ("bloqueado por confianza", extra.get("blocked_by_confidence"))) if on]
    return {"verdict": row["verdict"], "total": row["total"], "reason": reason, "flags": flags}


def _verdict_warning(v: dict[str, Any] | None) -> str:
    """Texto de advertencia para etapas que corren con un veredicto que no es ATACAR (vacio si no aplica)."""
    if not v or v["verdict"] == "ATACAR":
        return ""
    extra = f" [{', '.join(v['flags'])}]" if v["flags"] else ""
    if v["verdict"] == "DESCARTAR":
        return (f"ADVERTENCIA: veredicto DESCARTAR ({v['total']:.1f}/100) ignorado con --ignore-verdict: {v['reason']}{extra}. "
                "Esto no es una senal de que el nicho valga la pena.")
    return (f"ADVERTENCIA: veredicto {v['verdict']} ({v['total']:.1f}/100): {v['reason']}{extra}. "
            "Esto es un test de humo para investigar, no una senal de que el nicho valga la pena.")


def _verdict_gate(c: Ctx, stage: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(veredicto, resultado_skipped). Con DESCARTAR sin --ignore-verdict la etapa no corre."""
    v = _verdict_info(c)
    if v and v["verdict"] == "DESCARTAR" and not getattr(c.args, "ignore_verdict", False):
        why = f"veredicto DESCARTAR ({v['total']:.1f}/100): {v['reason']}"
        return v, {"status": "skipped", "summary": f"{stage} omitido por {why}. Usar --ignore-verdict para forzarlo.",
                   "data": {"verdict": v["verdict"], "skipped_by_verdict": True, "verdict_reason": v["reason"]}}
    return v, None


def stage_forge(c: Ctx) -> dict[str, Any]:
    v, skipped = _verdict_gate(c, "forge")
    if skipped:
        return skipped
    warn = _verdict_warning(v)
    if not c.args.product:
        wedge = c.stage_data("memo").get("wedge") or ""
        hint = f" Cuna sugerida por el memo: {wedge}" if wedge else ""
        return {"status": "skipped", "summary": "sin --product: no se generan ofertas." + hint, "data": {"suggested_wedge": wedge}}
    r = offer_forge.forge(c.conn, c.slug, c.args.product, c.cfg, price_hint=c.args.price_hint, ltv=c.args.ltv,
                          margin=c.args.margin, close_rate=c.args.close_rate, provider=c.provider(), presale=c.args.presale,
                          cta_url=getattr(c.args, "cta_url", None), out_dir=c.ddir / "kit", reports_dir=c.reports_dir,
                          urgency=getattr(c.args, "urgency", None), approved_claims=getattr(c.args, "approved_claims_list", None))
    w = r.get("winner") or {}
    if not r.get("ok"):
        why = "; ".join(str(n) for n in (r.get("notes") or [])[:3]) or "ganadora sin evidencia verificable o kit con problemas"
        return {"status": "blocked",
                "summary": (f"forge no valido la oferta ganadora '{w.get('name', '?')}': {why}"[:400] + (f" | {warn}" if warn else "")),
                "data": {"verdict_warning": warn, "winner_db_id": w.get("db_id"), "winner": w.get("name"), "kit_ok": False, "kit_dir": r.get("kit_dir"),
                         "report": r.get("report"), "offline": r.get("offline"), "status_counts": r.get("status_counts"),
                         "notes": (r.get("notes") or [])[:5], "reason": why}}
    pub = r.get("publishable", True)
    fb = r.get("fallback_reason") if r.get("fallback_used") else None
    return {"status": "partial" if r.get("fallback_used") else "ok",
            "summary": ((f"CAIDA A PLANTILLA OFFLINE: {fb or 'fallo de la IA'} | " if r.get("fallback_used") else "") + f"oferta ganadora '{w['name']}' (db_id {w['db_id']}), {r['concepts']} conceptos, "
                                        f"kit {'valido' if r['ok'] else 'CON PROBLEMAS'}, {'sin IA' if r['offline'] else r['provider']}"
                                        + ("" if pub else "; kit NO publicable: " + "; ".join(r.get("publish_blockers") or ["sin detalle"]))
                                        + (f" | {warn}" if warn else "")),
            "data": {"winner_db_id": w["db_id"], "winner": w["name"], "kit_ok": r["ok"], "kit_dir": r["kit_dir"],
                     "report": r["report"], "offline": r["offline"], "status_counts": r["status_counts"],
                     "publishable": pub, "publish_blockers": r.get("publish_blockers") or [], "verdict_warning": warn,
                     "fallback_used": bool(r.get("fallback_used")), "fallback_reason": fb, "notes": r["notes"][:5]}}


def stage_plan(c: Ctx) -> dict[str, Any]:
    v, skipped = _verdict_gate(c, "plan")
    if skipped:
        return skipped
    warn = _verdict_warning(v)
    forge = (c.state["stages"].get("forge") or {})
    if forge.get("status") != "ok" and not (forge.get("status") == "partial" and (forge.get("data") or {}).get("fallback_used")):
        why = forge.get("summary") or forge.get("error") or "etapa forge no ejecutada"
        return {"status": "skipped", "summary": f"sin oferta ganadora validada ({forge.get('status', 'sin ejecutar')}): {why}"[:400]}
    row = c.conn.execute("SELECT id FROM offer_candidates WHERE niche_slug=? AND status='ganadora' AND evidence_ok=1 "
                         "ORDER BY id DESC LIMIT 1", (c.slug,)).fetchone()
    if row is None:
        n = c.conn.execute("SELECT COUNT(*) FROM offer_candidates WHERE niche_slug=? AND status IN ('ganadora','ganadora_sin_evidencia')",
                           (c.slug,)).fetchone()[0]
        return {"status": "skipped", "summary": "ninguna oferta ganadora con evidencia verificada (evidence_ok=1)"
                + (": hay ganadora sin evidencia, no se planifica un test sobre ella" if n else "")}
    oid = int(row["id"])
    try:
        oname = str(json.loads(c.conn.execute("SELECT offer_json FROM offer_candidates WHERE id=?", (oid,)).fetchone()[0] or "{}").get("name") or "")
    except (ValueError, TypeError, AttributeError):
        oname = ""
    hypothesis = (f"Existe demanda pagable en {c.slug} con la oferta '{oname or oid}'") + (f" [{warn}]" if warn else "")
    ex = c.conn.execute("SELECT id, offer_candidate_id FROM experiments WHERE niche_slug=? AND status='PLANIFICADO' "
                        "AND (metrics_json IS NULL OR metrics_json='') ORDER BY id DESC LIMIT 1", (c.slug,)).fetchone()
    if ex:
        eid = int(ex["id"])
        if ex["offer_candidate_id"] != oid:  # forge regenera candidatas: se reapunta; los criterios de muerte no cambian
            # hypothesis/variable/control acompanan a la oferta (sin metricas el pre-registro no se altera) y queda rastro
            prev = c.conn.execute("SELECT posterior_json FROM experiments WHERE id=?", (eid,)).fetchone()[0]
            post = validation_scorecard._load_post(prev)
            post["retargets"] = list(post.get("retargets") or []) + [
                {"at": now_iso(), "from_offer_candidate_id": ex["offer_candidate_id"], "to_offer_candidate_id": oid}]
            c.conn.execute("UPDATE experiments SET offer_candidate_id=?, hypothesis=?, variable=?, control=?, posterior_json=? WHERE id=?",
                           (oid, hypothesis, "oferta+anuncio", None, json.dumps(post, ensure_ascii=False), eid))
            c.conn.commit()
        else:  # misma oferta: solo se refresca una hipotesis autogenerada (la advertencia de veredicto puede haber cambiado)
            cur_h = c.conn.execute("SELECT hypothesis FROM experiments WHERE id=?", (eid,)).fetchone()[0] or ""
            if cur_h.startswith(f"Existe demanda pagable en {c.slug}") and cur_h != hypothesis:
                c.conn.execute("UPDATE experiments SET hypothesis=? WHERE id=?", (hypothesis, eid))
                c.conn.commit()
    else:
        eid = validation_scorecard.plan_experiment(c.conn, c.slug, c.cfg, offer_candidate_id=oid, hypothesis=hypothesis)
    return {"status": "ok", "summary": f"experimento #{eid} PLANIFICADO para la oferta {oid}" + (" (reutilizado)" if ex else "")
            + (f" | {warn}" if warn else ""),
            "data": {"experiment_id": eid, "offer_candidate_id": oid, "verdict_warning": warn}}


STAGE_FUNCS: dict[str, Callable[[Ctx], dict[str, Any]]] = {
    "pain": stage_pain, "spy": stage_spy, "ingest": stage_ingest, "relevance": stage_relevance, "funnel": stage_funnel,
    "score": stage_score, "memo": stage_memo, "forge": stage_forge, "plan": stage_plan,
}


# --------------------------------------------------------------------------- reporte indice

def _fmt_dur(s: Any) -> str:
    try:
        return f"{float(s):.1f} s"
    except (TypeError, ValueError):
        return "-"


def _item_text(x: Any) -> str:
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)


EU_COUNTRIES = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
                "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}


def next_actions(conn: Any, slug: str, state: dict[str, Any]) -> list[str]:
    st = state.get("stages", {})
    counts = intel_db.niche_summary(conn, slug)["counts"]
    acts: list[str] = []
    for name in _profile_stages(state.get("profile")):
        rec = st.get(name) or {}
        if rec.get("status") == "error":
            acts.append(f"La etapa {name} fallo ({rec.get('error', '')[:160]}): corregir y re-correr con --resume --from-stage {name}.")
    if (st.get("spy") or {}).get("status") == "partial":
        fq = ((st["spy"].get("data") or {}).get("failed_queries")) or []
        acts.append("Spy parcial: algunas consultas fallaron (" + "; ".join(str(f)[:80] for f in fq[:3])
                    + "); reintentar solo esas con --queries y --stages spy,ingest.")
    if (st.get("forge") or {}).get("status") == "blocked":
        acts.append("Forge bloqueado: " + str((st["forge"].get("summary") or ""))[:200] + " Revisar la evidencia antes de planificar el test.")
    if (st.get("spy") or {}).get("status") == "blocked":
        acts.append("Meta bloqueo la captura: reintentar mas tarde, reducir --max-ads o pasar un ads.json con --ads-json.")
    if counts["ads"]:
        nrow = conn.execute("SELECT country FROM niches WHERE slug=?", (slug,)).fetchone()
        ctry = ((nrow["country"] if nrow else "") or "").strip().upper()
        dq = conn.execute("SELECT COUNT(*) AS n, SUM(CASE WHEN COALESCE(data_quality,'') IN ('','missing') THEN 1 ELSE 0 END) AS m "
                          "FROM ads WHERE niche_slug=?", (slug,)).fetchone()
        if ctry in EU_COUNTRIES and dq["n"] and (dq["m"] or 0) / dq["n"] > 0.5:
            acts.append(f"{dq['m']} de {dq['n']} anuncios del nicho ({ctry}, UE) tienen data_quality=missing (sin reach de la UE) y eso baja la "
                        "confianza: re-ejecutar spy con --fetch-eu-reach (opcional --eu-reach-limit N) y luego ingest,score.")
    if counts["ads"] == 0:
        acts.append("Faltan anuncios: correr con --queries (spy_meta.py) o pasar --ads-json.")
    if counts["pains"] + counts["objections"] == 0:
        acts.append("Faltan datos de dolor: correr con --subreddits (radar.py) o pasar --radar-json / --objections-json.")
    if counts["landings"] and not counts["landing_snapshots"]:
        acts.append("Hay landings sin capturar: correr la etapa funnel (python machine.py run --niche ... --stages funnel).")
    if counts["ad_teardowns"] == 0 and counts["ads"]:
        acts.append("Sin teardowns de video: correr skills/ad-spy/scripts/teardown_video.py y pasar --teardowns-json.")
    forge = st.get("forge") or {}
    if forge.get("status") == "skipped" and not (forge.get("data") or {}).get("skipped_by_verdict"):
        acts.append("Pasar --product para generar ofertas, conceptos y quiz.config.json" +
                    (f" (cuna sugerida: {forge['data']['suggested_wedge']})" if (forge.get("data") or {}).get("suggested_wedge") else "") + ".")
    if forge.get("status") == "ok" and not (forge.get("data") or {}).get("kit_ok", True):
        acts.append("El kit tiene problemas de evidencia o linter: revisar el reporte del kit antes de usarlo.")
    fdata = forge.get("data") or {}
    if forge.get("status") == "ok" and fdata.get("publishable") is False and fdata.get("kit_ok", True):
        acts.append("Kit NO publicable: " + "; ".join(str(b) for b in fdata.get("publish_blockers") or [])[:300]
                    + ". Definir --cta-url con la URL real de checkout (la evidencia de la oferta no depende de la URL).")
    for stage_name in ("forge", "plan"):
        rec_s = st.get(stage_name) or {}
        if (rec_s.get("data") or {}).get("skipped_by_verdict"):
            acts.append(f"{stage_name} omitido por veredicto DESCARTAR: ampliar fuentes o pasar a otro nicho; "
                        "usar --ignore-verdict solo si se quiere forzar un test de humo.")
        elif (rec_s.get("data") or {}).get("verdict_warning"):
            acts.append(f"Etapa {stage_name} corrio con advertencia de veredicto: " + str(rec_s["data"]["verdict_warning"])[:240])
    for e in conn.execute("SELECT id, status, decision FROM experiments WHERE niche_slug=? ORDER BY id DESC LIMIT 1", (slug,)):
        if e["status"] == "PLANIFICADO":
            acts.append(f"Cargar metricas del test con validation_scorecard.py evaluate --experiment {e['id']} --metrics-json <metricas.json> "
                        f"(o machine.py evaluate --niche {slug} --metrics-json <metricas.json>).")
        elif e["decision"]:
            acts.append(f"Experimento #{e['id']} con decision {e['decision']} ({e['status']}): ver el scorecard.")
    sc = st.get("score") or {}
    v = (sc.get("data") or {}).get("verdict")
    if v == "DESCARTAR":
        acts.append("Veredicto DESCARTAR con los datos actuales: ampliar consultas antes de abandonar o pasar a otro nicho.")
    elif v == "INVESTIGAR" and (sc.get("data") or {}).get("insufficient_data"):
        acts.append("Datos insuficientes para afirmar algo del nicho: completar las fuentes faltantes y re-correr con --force.")
    if not acts:
        acts.append("Sin acciones pendientes derivadas del estado.")
    return acts


def write_index(conn: Any, slug: str, state: dict[str, Any], reports_dir: Path, cfg: dict[str, Any]) -> Path:
    E = common.esc
    row = conn.execute("SELECT * FROM niche_scores WHERE niche_slug=? ORDER BY id DESC LIMIT 1", (slug,)).fetchone()
    nrow = conn.execute("SELECT name FROM niches WHERE slug=?", (slug,)).fetchone()
    name = (nrow["name"] if nrow else None) or slug
    if row:
        try:
            extra = json.loads(row["config_json"] or "{}")
        except ValueError:
            extra = {}
        tone = {"ATACAR": "teal", "DESCARTAR": "accent"}.get(row["verdict"], "")
        s1 = common.kpi_band([{"label": "Veredicto", "value": row["verdict"], "tone": tone},
                              {"label": "Score", "value": f"{row['total']:.1f}/100", "note": "heuristica v0 sin calibrar"},
                              {"label": "Anuncios", "value": intel_db.niche_summary(conn, slug)["counts"]["ads"]}])
        s1 += common.note_box(extra.get("verdict_reason", "") + (" Datos insuficientes." if extra.get("insufficient_data") else ""), "", "Motivo.")
    elif state.get("profile") == "infoproducto":
        s1 = common.note_box("Perfil infoproducto: el score B2B no aplica; el ranking sale de la etapa transfer.", "")
    else:
        s1 = common.note_box("Todavia no hay score: la etapa score no corrio.", "warn")
    for stage_name in ("forge", "plan"):
        vw = ((state.get("stages", {}).get(stage_name) or {}).get("data") or {}).get("verdict_warning")
        if vw:
            s1 += common.note_box(str(vw), "warn", f"Advertencia ({stage_name})")
    rows = []
    for name_ in _profile_stages(state.get("profile")):
        rec = state.get("stages", {}).get(name_)
        if rec is None:
            rows.append([name_, "sin ejecutar", "-", ""])
        else:
            rows.append([name_, rec.get("status", ""), _fmt_dur(rec.get("duration_s")),
                         rec.get("summary") or rec.get("error") or ""])
    s2 = common.table(["Etapa", "Estado", "Duracion", "Resumen"], rows, numeric_cols=(2,))
    if state.get("margin_warning"):
        s2 += common.note_box(str(state["margin_warning"]), "warn", "Aviso de margen")
    if state.get("close_rate_warning"):
        s2 += common.note_box(str(state["close_rate_warning"]), "warn", "Aviso de close-rate")
    fd = (state.get("stages", {}).get("funnel") or {}).get("data") or {}
    for key, title in (("destinations", "Destinos del funnel"), ("skipped_items", "Landings saltadas"), ("error_items", "Landings con error")):
        items = fd.get(key)
        if isinstance(items, dict):
            items = [f"{k}: {v}" for k, v in items.items()]
        if items:
            s2 += f"<h3>{E(title)}</h3><ul>" + "".join(f"<li>{E(_item_text(x))}</li>" for x in items[:30]) + "</ul>"
    links = []
    for label, fname in (("Funnel spy", f"funnel-{slug}.html"), ("Memo de oportunidad", f"memo-{slug}.html"),
                         ("Kit de campana", f"kit-{slug}.html"), ("Scorecard de validacion", f"scorecard-{slug}.html"),
                         ("Ranking de nichos", "ranking-nichos.html")):
        if (reports_dir / fname).exists():
            links.append(f'<li><a href="{E(fname)}">{E(label)}</a> <span class="muted">({E(fname)})</span></li>')
    s3 = f"<ul>{''.join(links)}</ul>" if links else '<p class="muted">Todavia no hay reportes generados.</p>'
    s4 = "<ul>" + "".join(f"<li>{E(a)}</li>" for a in next_actions(conn, slug, state)) + "</ul>"
    html = common.render_page(f"Maquina de oportunidades: {name}", "BUILD 08 // RUNNER",
                              f"Estado de punta a punta del nicho {slug}. Score heuristico v0 sin calibrar; demanda y saturacion se leen por separado.",
                              [{"num": "01", "title": "Veredicto y score", "html": s1}, {"num": "02", "title": "Etapas", "html": s2},
                               {"num": "03", "title": "Reportes del nicho", "html": s3}, {"num": "04", "title": "Proximas acciones", "html": s4}])
    _ = cfg
    return common.write_report(f"maquina-{slug}", html, reports_dir)


# --------------------------------------------------------------------------- comandos

def _select_stages(args: argparse.Namespace) -> list[str]:
    stages = _profile_stages(getattr(args, "profile", None))
    if args.stages:
        names = [s.strip() for s in args.stages.split(",") if s.strip()]
        bad = [s for s in names if s not in stages]
        if bad:
            raise SystemExit(f"[ERROR] etapas desconocidas: {', '.join(bad)} (validas: {', '.join(stages)})")
        return [s for s in stages if s in names]
    if args.from_stage:
        if args.from_stage not in stages:
            raise SystemExit(f"[ERROR] --from-stage desconocida: {args.from_stage} (validas: {', '.join(stages)})")
        return stages[stages.index(args.from_stage):]
    return stages


def _dirs(args: argparse.Namespace, slug: str) -> tuple[Path, Path]:
    base = Path(args.data_dir) if args.data_dir else REPO_ROOT / "intel-data"
    rdir = Path(args.reports_dir) if args.reports_dir else REPO_ROOT / "reportes"
    return base / slug, rdir


def cmd_run(args: argparse.Namespace, hooks: Hooks) -> int:
    slug = slugify(args.slug or args.niche)
    cfg = common.load_config(args.config)
    ddir, rdir = _dirs(args, slug)
    ddir.mkdir(parents=True, exist_ok=True)
    selected = _select_stages(args)
    info_cfg: dict[str, Any] = {}
    if args.profile == "infoproducto":
        try:
            info_cfg = info_config.load_info_config(args.info_config)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"[ERROR] --info-config invalido: {exc}")
    try:
        args.urgency = offer_forge.parse_urgency(getattr(args, "urgency_type", None), getattr(args, "urgency_basis", None))
    except ValueError as exc:
        raise SystemExit(f"[ERROR] {exc}")
    args.approved_claims_list = None
    if getattr(args, "approved_claims", None):
        try:
            args.approved_claims_list = offer_forge.lint.load_approved_claims(args.approved_claims)
        except ValueError as exc:
            raise SystemExit(f"[ERROR] {exc}")
    try:
        args.margin, margin_warn = common.norm_margin(args.margin)
    except ValueError as exc:
        raise SystemExit(f"[ERROR] --margin invalido: {exc}")
    if margin_warn:
        print(f"[aviso] {margin_warn}")
    try:
        args.close_rate, close_warn = common.norm_fraction(args.close_rate, "close_rate")
    except ValueError as exc:
        raise SystemExit(f"[ERROR] --close-rate invalido: {exc}")
    if close_warn:
        print(f"[aviso] {close_warn}")
    state = _load_state(ddir, slug)
    state["margin_warning"] = margin_warn
    state["close_rate_warning"] = close_warn
    state["niche"] = args.niche
    state["slug"] = slug
    state["provider"] = args.provider
    info_mode = args.profile == "infoproducto"
    if info_mode:
        state["profile"] = "infoproducto"
    else:
        state.pop("profile", None)
    conn = intel_db.connect(args.db)
    ctx = Ctx(args, cfg, conn, slug, ddir, rdir, state)
    errors = 0
    halted_by: str | None = None  # etapa nueva del perfil que devolvio blocked: las siguientes no corren
    try:
        if info_mode:
            ctx.info_cfg = info_cfg
            intel_db.upsert_niche(conn, slug, args.niche, args.country.upper() if args.country else None, args.language)
            conn.execute("UPDATE niches SET business_profile='infoproducto' WHERE slug=?", (slug,))
            conn.commit()
        for name in selected:
            prev = state["stages"].get(name)
            if args.resume and not args.force and prev and prev.get("status") == "ok":
                print(f"[resume] {name}: ya ok, se salta")
                continue
            t0 = time.monotonic()
            rec: dict[str, Any] = {"started_at": now_iso()}
            try:
                if halted_by:
                    res = {"status": "skipped", "summary": f"detenida: la etapa {halted_by} quedo blocked"}
                else:
                    hook = hooks.get(f"before:{name}")
                    if hook:
                        hook(conn, slug, cfg)
                    if info_mode and name in info_stages.STAGE_MODULES:
                        res = stage_info_module(ctx, name)
                        if res.get("status") == "blocked":
                            halted_by = name
                    else:
                        res = STAGE_FUNCS[name](ctx)
                rec.update({"status": res.get("status", "ok"), "summary": res.get("summary", ""), "data": res.get("data") or {}})
            except Exception as exc:  # noqa: BLE001  (una etapa fallida no aborta las demas)
                rec.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"[:600],
                            "traceback": traceback.format_exc()[-1500:]})
            rec["duration_s"] = round(time.monotonic() - t0, 2)
            rec["finished_at"] = now_iso()
            state["stages"][name] = rec
            _save_state(ddir, state)
            if rec["status"] == "error":
                errors += 1
            print(f"[{rec['status']}] {name} ({_fmt_dur(rec['duration_s'])}): {rec.get('summary') or rec.get('error', '')}")
        _save_state(ddir, state)
        try:
            idx = write_index(conn, slug, state, rdir, cfg)
            print(f"Reporte indice: {idx}")
        except Exception as exc:  # noqa: BLE001
            print(f"[ERROR] no se pudo escribir el reporte indice: {type(exc).__name__}: {exc}", file=sys.stderr)
            errors += 1
    finally:
        conn.close()
    print(f"Estado: {_state_path(ddir)}")
    return 1 if errors else 0


def cmd_status(args: argparse.Namespace, hooks: Hooks) -> int:
    del hooks
    cfg = common.load_config(args.config)
    conn = intel_db.connect(args.db)
    try:
        if args.all:
            ranking = niche_score.rank_niches(conn, cfg)
            if not ranking:
                print("Sin nichos puntuados.")
            for r in ranking:
                print(f"{r['total']:6.1f}  {r['verdict']:<10} {r['niche']}  {r.get('verdict_reason', '')}")
            return 0
        if not args.niche:
            print("[ERROR] indica --niche S o --all", file=sys.stderr)
            return 2
        slug = slugify(args.niche)
        ddir, _ = _dirs(args, slug)
        state = _load_state(ddir, slug)
        print(f"Nicho: {slug}")
        for name in _profile_stages(state.get("profile")):
            rec = state["stages"].get(name)
            print(f"  {name:<10} {rec['status'] if rec else 'sin ejecutar':<12} {_fmt_dur(rec.get('duration_s')) if rec else '':>9}  "
                  f"{(rec.get('summary') or rec.get('error') or '') if rec else ''}")
        print(json.dumps(intel_db.niche_summary(conn, slug), ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


def cmd_evaluate(args: argparse.Namespace, hooks: Hooks) -> int:
    del hooks
    cfg = common.load_config(args.config)
    slug = slugify(args.niche)
    ddir, rdir = _dirs(args, slug)
    conn = intel_db.connect(args.db)
    try:
        exps = validation_scorecard.list_experiments(conn, slug)
        open_ids = [e["id"] for e in exps if e["status"] != "CERRADO"]
        eid = args.experiment if args.experiment is not None else (open_ids[-1] if open_ids else None)
        if eid is None:
            msg = ("todos sus experimentos estan CERRADOS: planificar uno nuevo o usar --experiment N --force" if exps
                   else "no tiene experimentos: correr la etapa plan primero")
            print(f"[ERROR] el nicho {slug} {msg}", file=sys.stderr)
            return 1
        metrics = json.loads(Path(args.metrics_json).read_text(encoding="utf-8-sig"))
        res = validation_scorecard.evaluate(conn, eid, metrics, cfg, force=bool(getattr(args, "force", False)))
        out = validation_scorecard.write_scorecard_report(conn, eid, res, rdir)
        state = _load_state(ddir, slug)
        state.setdefault("evaluations", []).append({"experiment_id": eid, "decision": res["decision"], "at": now_iso()})
        _save_state(ddir, state)
        idx = write_index(conn, slug, state, rdir, cfg)
        print(f"Decision: {res['decision']} ({res['reason']})")
        print(f"Proxima accion: {res['next_action']}")
        print(f"Scorecard: {out}")
        print(f"Reporte indice: {idx}")
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Build 08: runner de la maquina de oportunidades")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--db")
        p.add_argument("--reports-dir")
        p.add_argument("--data-dir")
        p.add_argument("--config")

    r = sub.add_parser("run", help="corre las etapas del pipeline")
    r.add_argument("--niche", required=True)
    r.add_argument("--slug")
    r.add_argument("--country", default="ES")
    r.add_argument("--language", default="es")
    r.add_argument("--queries", nargs="+")
    r.add_argument("--subreddits", nargs="+")
    r.add_argument("--youtube", nargs="+")
    r.add_argument("--ads-json", nargs="+")
    r.add_argument("--radar-json", nargs="+")
    r.add_argument("--objections-json", nargs="+")
    r.add_argument("--teardowns-json", nargs="+")
    r.add_argument("--product", help="que vendes y la cuna, en 1-2 frases")
    r.add_argument("--price-hint", type=float)
    r.add_argument("--ltv", type=float)
    r.add_argument("--margin", type=float, help="fraccion 0-1 (1-100 se normaliza con aviso)")
    r.add_argument("--close-rate", type=float, help="fraccion 0-1 (1-100 se normaliza con aviso)")
    r.add_argument("--cta-url", help="URL real de checkout del quiz (sin ella el kit sale NO publicable)")
    r.add_argument("--urgency-type", help="urgencia REAL declarada por el operador: deadline|capacity|price_increase (con --urgency-basis)")
    r.add_argument("--urgency-basis", help="base verificable de la urgencia; el modelo nunca declara urgencia")
    r.add_argument("--approved-claims", help="JSON [{text, source}] de pruebas/afirmaciones aprobadas por el operador (source obligatorio)")
    r.add_argument("--ignore-verdict", action="store_true", help="correr forge/plan aunque el veredicto sea DESCARTAR")
    r.add_argument("--presale", action="store_true")
    r.add_argument("--fetch-eu-reach", action="store_true", help="spy: pasa --fetch-eu-reach a spy_meta.py (reach UE; opt-in, mas lento)")
    r.add_argument("--eu-reach-limit", type=int, help="spy: maximo de paginas de detalle con --fetch-eu-reach (default de spy_meta: 5)")
    r.add_argument("--max-ads", type=int, default=25)
    r.add_argument("--max-landings", type=int, default=8)
    r.add_argument("--provider", default="auto", help="auto | none | claude-cli | agy-cli | ...")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--stages", help="lista separada por comas (pain,spy,ingest,relevance,funnel,score,memo,forge,plan), ej. score,memo")
    g.add_argument("--from-stage", help="etapa desde la que correr (validas segun --profile)")
    r.add_argument("--profile", choices=list(PROFILES), default="b2b", help="b2b (default) | infoproducto (etapas de info_stages.py)")
    r.add_argument("--info-config", help="infoproduct.config.json alternativo (solo --profile infoproducto)")
    r.add_argument("--dest-country", nargs="+", help="infoproducto: pais(es) destino del traslado")
    r.add_argument("--dest-queries", nargs="+", help="infoproducto: consultas de Meta Ad Library en el destino")
    r.add_argument("--dest-ads-json", nargs="+", help="infoproducto: ads.json del destino (sin red)")
    r.add_argument("--target-industry", help="infoproducto: industria destino del traslado")
    r.add_argument("--sales-inbox", help="infoproducto: carpeta/archivo con conversaciones de venta")
    r.add_argument("--insights-json", nargs="+", help="infoproducto: insights de Meta exportados para la auditoria")
    r.add_argument("--live-meta", action="store_true", help="infoproducto: permitir leer Meta en vivo (opt-in)")
    r.add_argument("--resume", action="store_true", help="salta etapas ya ok")
    r.add_argument("--force", action="store_true", help="re-ejecuta etapas ya ok")
    r.add_argument("--funnel-delay", type=float, default=2.0, help="pausa por dominio en funnel_spy (s)")
    r.add_argument("--funnel-render", default="auto", choices=["auto", "httpx", "playwright"])
    common_args(r)

    s = sub.add_parser("status", help="estado de un nicho o ranking de todos")
    s.add_argument("--niche")
    s.add_argument("--all", action="store_true")
    common_args(s)

    e = sub.add_parser("evaluate", help="evalua un experimento con metricas")
    e.add_argument("--niche", required=True)
    e.add_argument("--metrics-json", required=True)
    e.add_argument("--experiment", type=int, help="por defecto el ultimo experimento no cerrado")
    e.add_argument("--force", action="store_true", help="reevaluar un experimento CERRADO (deja reopened_at)")
    common_args(e)
    return ap


def main(argv: list[str] | None = None, hooks: Hooks | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    fn = {"run": cmd_run, "status": cmd_status, "evaluate": cmd_evaluate}[args.cmd]
    try:
        return fn(args, hooks or {})
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
