#!/usr/bin/env python3
"""intel.db de Build 08: esquema, ingestas idempotentes y consultas.

API publica estable (conn = sqlite3.Connection con row_factory=sqlite3.Row):
    connect(db_path=None) -> conn               env INTEL_DB o REPO_ROOT/intel.db; crea esquema
    upsert_niche(conn, slug, name=None, country=None, language=None, notes=None) -> str
    canonicalize_url(url) -> str                sin utm_*/fbclid/etc, host en minusculas
    domain_of(url) -> str                       host sin 'www.'
    ingest_ads_json(conn, niche_slug, path) -> dict   (competitors, ads, landings, ...)
    ingest_teardowns_json(conn, niche_slug, path) -> dict
    ingest_objections_json(conn, niche_slug, path) -> dict
    ingest_radar_json(conn, niche_slug, path) -> dict
    niche_summary(conn, slug) -> {"niche","exists","name","country","language","counts":{tabla:n}}
    niche_corpus(conn, slug) -> {"niche","ads":[...],"pains":[...],"objections":[...],
                                 "offers":[...],"transcripts":[...]}   cada item {"text","ref"}
    find_quote(corpus, quote) -> ref | None      substring literal tras normalizar
                                                 espacios/mayusculas/comillas tipograficas
Idempotencia: re-ingestar no duplica; actualiza last_seen y conserva first_seen.
Extras sobre la spec (solo anadidos): pains.title/comments/date; indices UNIQUE para
objections(niche_slug,category,label,source) y hooks(niche_slug,source,ad_archive_id,text).
No hay FK a niches (las ingestas crean el nicho); si hay FK estructurales (ads->competitors,
landings->competitors, snapshots/offers/change_events->landings).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO_ROOT, now_iso  # noqa: E402

SCHEMA = """
CREATE TABLE IF NOT EXISTS niches(
  slug TEXT PRIMARY KEY, name TEXT, country TEXT, language TEXT, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS competitors(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, page_id TEXT, page_name TEXT NOT NULL,
  domain TEXT, first_seen TEXT, last_seen TEXT, UNIQUE(niche_slug, page_name));
CREATE TABLE IF NOT EXISTS ads(
  niche_slug TEXT NOT NULL, ad_archive_id TEXT NOT NULL, competitor_id INTEGER REFERENCES competitors(id),
  country TEXT, fingerprint TEXT, copy_fingerprint TEXT, format TEXT, title TEXT, body TEXT, cta_text TEXT,
  link_url TEXT, landing_domain TEXT, start_date TEXT, days_active INTEGER, is_active INTEGER, signal TEXT,
  copy_variant_count INTEGER, duplicate_count INTEGER, eu_total_reach INTEGER, data_quality TEXT,
  first_seen TEXT, last_seen TEXT, PRIMARY KEY(niche_slug, ad_archive_id));
CREATE TABLE IF NOT EXISTS ad_teardowns(
  niche_slug TEXT NOT NULL, ad_archive_id TEXT NOT NULL, hook_type TEXT, hook_0_3s TEXT, core_angle TEXT,
  framework_structure TEXT, offer_detected TEXT, taxonomy_json TEXT, transcript TEXT,
  PRIMARY KEY(niche_slug, ad_archive_id));
CREATE TABLE IF NOT EXISTS landings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, competitor_id INTEGER REFERENCES competitors(id),
  url TEXT, canonical_url TEXT NOT NULL, UNIQUE(niche_slug, canonical_url));
CREATE TABLE IF NOT EXISTS landing_snapshots(
  id INTEGER PRIMARY KEY AUTOINCREMENT, landing_id INTEGER NOT NULL REFERENCES landings(id), captured_at TEXT,
  http_status INTEGER, content_hash TEXT, html_path TEXT, screenshot_path TEXT, text_excerpt TEXT,
  extractor_version TEXT, provider TEXT, extraction_json TEXT, UNIQUE(landing_id, content_hash));
CREATE TABLE IF NOT EXISTS observed_offers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, landing_id INTEGER NOT NULL REFERENCES landings(id),
  snapshot_id INTEGER REFERENCES landing_snapshots(id), promise TEXT, price_amount REAL, price_currency TEXT,
  billing TEXT, guarantee_type TEXT, guarantee_days INTEGER, bonuses_json TEXT, urgency TEXT, order_bump TEXT,
  upsell TEXT, cta TEXT, evidence_json TEXT, confidence REAL);
CREATE TABLE IF NOT EXISTS change_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, landing_id INTEGER NOT NULL REFERENCES landings(id), detected_at TEXT,
  field TEXT, old_value TEXT, new_value TEXT);
CREATE TABLE IF NOT EXISTS pains(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, source TEXT, quote TEXT, url TEXT, score REAL,
  UNIQUE(niche_slug, url));
CREATE TABLE IF NOT EXISTS objections(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, category TEXT, label TEXT, count INTEGER,
  quotes_json TEXT, suggested_angle TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS niche_scores(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, scored_at TEXT, total REAL, verdict TEXT,
  components_json TEXT, gates_json TEXT, config_json TEXT);
CREATE TABLE IF NOT EXISTS offer_candidates(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, created_at TEXT, rank INTEGER, judge_score REAL,
  offer_json TEXT, evidence_ok INTEGER, lint_json TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS hooks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, source TEXT, concept_id TEXT, angle TEXT,
  format TEXT, text TEXT, evidence_ref TEXT, ad_archive_id TEXT, status TEXT, performance_json TEXT);
CREATE TABLE IF NOT EXISTS experiments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, offer_candidate_id INTEGER, hypothesis TEXT,
  variable TEXT, control TEXT, metric_primary TEXT, kill_criteria_json TEXT, budget_cap_usd REAL, status TEXT,
  started_at TEXT, ended_at TEXT, metrics_json TEXT, posterior_json TEXT, decision TEXT, learning TEXT);
CREATE TABLE IF NOT EXISTS learnings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, created_at TEXT, scope TEXT, rule TEXT,
  evidence_level TEXT, n INTEGER, source_experiment_id INTEGER);
"""

# (tabla, columna, declaracion): columnas anadidas sobre la spec; tambien sirven de migracion
EXTRA_COLUMNS = [
    ("pains", "title", "TEXT"),
    ("pains", "comments", "INTEGER"),
    ("pains", "date", "TEXT"),
    ("pains", "first_seen", "TEXT"),
    ("pains", "last_seen", "TEXT"),
    # Relevancia del anunciante respecto del nicho (la escribe relevance.py).
    # relevance: 'unknown' | 'relevant' | 'irrelevant'
    # relevance_role: competidor_directo | adyacente | cliente_del_competidor | irrelevante
    # relevance_source: ai | keywords | manual
    ("competitors", "relevance", "TEXT DEFAULT 'unknown'"),
    ("competitors", "relevance_role", "TEXT"),
    ("competitors", "relevance_reason", "TEXT"),
    ("competitors", "relevance_source", "TEXT"),
    # conteo por fuente de cada objecion ({"<source>": n}); count = suma -> re-ingestar no infla
    ("objections", "source_counts_json", "TEXT"),
]

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_ads_comp ON ads(niche_slug, competitor_id)",
    "CREATE INDEX IF NOT EXISTS idx_ads_days ON ads(niche_slug, days_active)",
    "CREATE INDEX IF NOT EXISTS idx_landings_comp ON landings(competitor_id)",
    "CREATE INDEX IF NOT EXISTS idx_snap_landing ON landing_snapshots(landing_id)",
    "CREATE INDEX IF NOT EXISTS idx_scores_niche ON niche_scores(niche_slug, scored_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_objections_label ON objections(niche_slug, category, label)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_pains_url ON pains(niche_slug, url)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_hooks ON hooks(niche_slug, source, COALESCE(ad_archive_id,''), text)",
]

COUNT_TABLES = [
    "competitors", "ads", "ad_teardowns", "landings", "landing_snapshots", "observed_offers", "change_events",
    "pains", "objections", "niche_scores", "offer_candidates", "hooks", "experiments", "learnings",
]

TRACKING_PARAMS = {
    "fbclid", "gclid", "gbraid", "wbraid", "msclkid", "dclid", "yclid", "ttclid", "twclid", "igshid", "mc_cid",
    "mc_eid", "_ga", "_gl", "ref", "ref_src", "fb_source", "campaign_id", "adset_id", "ad_id", "placement",
    "site_source_name", "utm_id",
}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def _dedupe_before_unique(conn: sqlite3.Connection) -> None:
    """Elimina duplicados que impedirian crear los indices UNIQUE (DB previas). Objeciones: conserva la fila con
    mas citas (desempata la mas antigua); pains y hooks: la mas antigua."""
    conn.execute("DROP INDEX IF EXISTS ux_objections")  # version previa (con source): subsumida por ux_objections_label
    groups: dict[tuple, list[tuple[int, int]]] = {}
    for r in conn.execute("SELECT id, niche_slug, COALESCE(category,''), COALESCE(label,''), quotes_json FROM objections ORDER BY id"):
        try:
            n = len(json.loads(r[4] or "[]"))
        except ValueError:
            n = 0
        groups.setdefault((r[1], r[2], r[3]), []).append((r[0], n))
    for rows in groups.values():
        if len(rows) > 1:
            keep = max(rows, key=lambda t: (t[1], -t[0]))[0]
            conn.executemany("DELETE FROM objections WHERE id=?", [(i,) for i, _ in rows if i != keep])
    conn.execute("UPDATE objections SET category='' WHERE category IS NULL")
    conn.execute("UPDATE objections SET label='' WHERE label IS NULL")
    conn.execute("DELETE FROM pains WHERE url IS NOT NULL AND id NOT IN (SELECT MIN(id) FROM pains GROUP BY niche_slug, url)")
    conn.execute("DELETE FROM hooks WHERE id NOT IN (SELECT MIN(id) FROM hooks GROUP BY niche_slug, source, "
                 "COALESCE(ad_archive_id,''), text)")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for table, col, decl in EXTRA_COLUMNS:
        _ensure_column(conn, table, col, decl)
    _dedupe_before_unique(conn)
    for ddl in INDEXES:
        conn.execute(ddl)
    conn.commit()
    from info_schema import init_info_schema; init_info_schema(conn)  # noqa: E402,E702 (import perezoso, evita ciclo)


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Abre (y crea/migra) la DB. Orden: argumento, env INTEL_DB, REPO_ROOT/intel.db."""
    path = Path(db_path) if db_path else Path(os.getenv("INTEL_DB") or REPO_ROOT / "intel.db")
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    return conn


# --------------------------------------------------------------------------- helpers

def _load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _int(v: Any, default: int | None = None) -> int | None:
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _float(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def domain_of(url: str) -> str:
    try:
        host = urlsplit(url if "//" in url else "//" + url).hostname or ""
    except ValueError:
        return ""
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def canonicalize_url(url: str) -> str:
    """Esquema/host en minusculas, sin fragmento, sin parametros de tracking (utm_*, fbclid, gclid...),
    query ordenada, sin '/' final (salvo raiz). Devuelve '' si no es http(s) valido."""
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    elif "://" not in url:
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"^[^/:]+:\d+(/|$)", url):
            return ""  # mailto:, tel:, javascript:, ...
        url = "https://" + url
    try:
        p = urlsplit(url)
        if p.scheme.lower() not in ("http", "https") or not p.hostname:
            return ""
        port = p.port  # ValueError si no es numerico o esta fuera de rango
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
        q.sort()
        path = p.path or "/"
        if len(path) > 1:
            path = path.rstrip("/") or "/"
        host = p.hostname.lower()
        if ":" in host:  # IPv6: hostname quita los corchetes
            host = f"[{host}]"
        netloc = host + (f":{port}" if port and port not in (80, 443) else "")
        return urlunsplit((p.scheme.lower(), netloc, path, urlencode(q), ""))
    except (ValueError, TypeError, AttributeError):
        return ""


def upsert_niche(conn: sqlite3.Connection, slug: str, name: str | None = None, country: str | None = None,
                 language: str | None = None, notes: str | None = None) -> str:
    """Crea el nicho si no existe; solo actualiza campos no-None. Devuelve slug."""
    conn.execute("INSERT OR IGNORE INTO niches(slug, name, created_at) VALUES(?,?,?)", (slug, name or slug, now_iso()))
    for col, val in (("name", name), ("country", country), ("language", language), ("notes", notes)):
        if val is not None:
            conn.execute(f"UPDATE niches SET {col}=? WHERE slug=?", (val, slug))
    conn.commit()
    return slug


def _competitor_id(conn: sqlite3.Connection, niche: str, page_name: str, page_id: str, domain: str, ts: str) -> int:
    conn.execute(
        """INSERT INTO competitors(niche_slug, page_id, page_name, domain, first_seen, last_seen)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(niche_slug, page_name) DO UPDATE SET
             last_seen=excluded.last_seen,
             page_id=COALESCE(NULLIF(excluded.page_id,''), competitors.page_id),
             domain=COALESCE(NULLIF(competitors.domain,''), NULLIF(excluded.domain,''), competitors.domain)""",
        (niche, page_id or "", page_name, domain or "", ts, ts),
    )
    return conn.execute("SELECT id FROM competitors WHERE niche_slug=? AND page_name=?", (niche, page_name)).fetchone()[0]


# --------------------------------------------------------------------------- ingestas

class _Rows:
    """Transaccion unica por archivo con savepoint por fila: una fila invalida se registra y no aborta;
    una excepcion inesperada hace rollback de todo el archivo y se relanza."""

    ROW_ERRORS = (ValueError, TypeError, AttributeError, KeyError, sqlite3.IntegrityError)

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.skipped = 0
        self.examples: list[str] = []
        self._n = 0

    def __enter__(self) -> "_Rows":
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")
        return self

    def skip(self, idx: int, reason: str) -> None:
        self.skipped += 1
        if len(self.examples) < 5:
            self.examples.append(f"fila {idx}: {reason}"[:200])

    def row(self, idx: int):
        return _RowCtx(self, idx)

    def __exit__(self, et, ev, tb) -> bool:
        if et is not None:
            self.conn.rollback()
            return False
        self.conn.commit()
        return False

    def stats(self) -> dict[str, Any]:
        return {"skipped_rows": self.skipped, "skipped_examples": list(self.examples)}


class _RowCtx:
    def __init__(self, rows: _Rows, idx: int) -> None:
        self.rows, self.idx = rows, idx
        rows._n += 1
        self.name = f"sp_row{rows._n}"

    def __enter__(self) -> "_RowCtx":
        self.rows.conn.execute(f"SAVEPOINT {self.name}")
        return self

    def __exit__(self, et, ev, tb) -> bool:
        conn = self.rows.conn
        if et is None:
            conn.execute(f"RELEASE {self.name}")
            return False
        if issubclass(et, _Rows.ROW_ERRORS):
            conn.execute(f"ROLLBACK TO {self.name}")
            conn.execute(f"RELEASE {self.name}")
            self.rows.skip(self.idx, f"{et.__name__}: {ev}")
            return True
        return False  # inesperada: la transaccion del archivo hace rollback en _Rows.__exit__


def _as_list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


def ingest_ads_json(conn: sqlite3.Connection, niche_slug: str, path: str | Path) -> dict[str, Any]:
    """Ingesta la salida de spy_meta (``{"meta":..., "ads":[...]}`` o lista). Crea competidores por
    ``page_name`` (fallback ``page_id``), deriva ``landing_domain`` y registra ``landings`` por
    ``link_url`` canonico distinto. Pais: ``ad.country`` o ``meta.country``.
    Una transaccion por archivo; filas invalidas -> ``skipped_rows`` / ``skipped_examples`` (max 5)."""
    data = _load_json(path)
    ads = _as_list(data.get("ads", []) if isinstance(data, dict) else data)
    meta_country = ((data.get("meta") or {}).get("country") if isinstance(data, dict) and isinstance(data.get("meta"), dict) else "") or ""
    upsert_niche(conn, niche_slug)
    ts = now_iso()
    new_ads = new_landings = 0
    comps: set[int] = set()
    landing_keys: set[str] = set()
    with _Rows(conn) as rows:
        for i, ad in enumerate(ads):
            if not isinstance(ad, dict):
                rows.skip(i, f"se esperaba un objeto, llego {type(ad).__name__}")
                continue
            ad_id = str(ad.get("ad_archive_id") or "").strip()
            page_name = str(ad.get("page_name") or ad.get("page_id") or "").strip()
            if not ad_id or not page_name:
                rows.skip(i, "sin ad_archive_id o page_name")
                continue
            with rows.row(i):
                link = str(ad.get("link_url") or "").strip()
                canon = canonicalize_url(link)  # nunca lanza: URL invalida -> '' (anuncio sin landing)
                dom = domain_of(canon) if canon else ""
                cid = _competitor_id(conn, niche_slug, page_name, str(ad.get("page_id") or ""), dom, ts)
                existed = conn.execute("SELECT 1 FROM ads WHERE niche_slug=? AND ad_archive_id=?", (niche_slug, ad_id)).fetchone()
                conn.execute(
                    """INSERT INTO ads(niche_slug, ad_archive_id, competitor_id, country, fingerprint, copy_fingerprint,
                         format, title, body, cta_text, link_url, landing_domain, start_date, days_active, is_active, signal,
                         copy_variant_count, duplicate_count, eu_total_reach, data_quality, first_seen, last_seen)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(niche_slug, ad_archive_id) DO UPDATE SET
                         competitor_id=excluded.competitor_id, country=excluded.country, fingerprint=excluded.fingerprint,
                         copy_fingerprint=excluded.copy_fingerprint, format=excluded.format, title=excluded.title,
                         body=excluded.body, cta_text=excluded.cta_text, link_url=excluded.link_url,
                         landing_domain=excluded.landing_domain, start_date=excluded.start_date,
                         days_active=excluded.days_active, is_active=excluded.is_active, signal=excluded.signal,
                         copy_variant_count=excluded.copy_variant_count, duplicate_count=excluded.duplicate_count,
                         eu_total_reach=excluded.eu_total_reach, data_quality=excluded.data_quality,
                         last_seen=excluded.last_seen""",
                    (niche_slug, ad_id, cid, str(ad.get("country") or meta_country or "").upper(),
                     str(ad.get("fingerprint") or ""), str(ad.get("copy_fingerprint") or ""), ad.get("format") or "",
                     ad.get("title") or "", ad.get("body") or "", ad.get("cta_text") or "", link, dom,
                     ad.get("start_date") or "", _int(ad.get("days_active"), 0), 1 if ad.get("is_active") else 0,
                     ad.get("signal") or "", _int(ad.get("copy_variant_count"), 1), _int(ad.get("duplicate_count"), 1),
                     _int(ad.get("eu_total_reach")), str(ad.get("data_quality") or "missing"), ts, ts),
                )
                comps.add(cid)
                if not existed:
                    new_ads += 1
                if canon:
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO landings(niche_slug, competitor_id, url, canonical_url) VALUES(?,?,?,?)",
                        (niche_slug, cid, link, canon))
                    if cur.rowcount:
                        new_landings += 1
                    landing_keys.add(canon)
    return {"ads_in_file": len(ads), "ads_new": new_ads, "ads_skipped": rows.skipped, "competitors_seen": len(comps),
            "landings_seen": len(landing_keys), "landings_new": new_landings, **rows.stats()}


def ingest_teardowns_json(conn: sqlite3.Connection, niche_slug: str, path: str | Path) -> dict[str, Any]:
    """Ingesta ``{"items":[...]}`` de teardown_video. Tolera ``ai_breakdown`` null (solo transcript).
    Inserta hooks de competidor (``source='competitor'``) cuando hay texto de hook."""
    data = _load_json(path)
    items = _as_list(data.get("items", []) if isinstance(data, dict) else data)
    upsert_niche(conn, niche_slug)
    n = hooks = 0
    with _Rows(conn) as rows:
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                rows.skip(i, f"se esperaba un objeto, llego {type(it).__name__}")
                continue
            ad_id = str(it.get("ad_archive_id") or "").strip()
            if not ad_id:
                continue
            ai = it.get("ai_breakdown") or {}
            tr = it.get("transcript") or {}
            if isinstance(tr, str):
                tr = {"full_text": tr}
            hook = (ai.get("audio_hook_0_3s") or tr.get("hook_0_3s") or ai.get("on_screen_text_0_3s") or "").strip()
            conn.execute(
                """INSERT INTO ad_teardowns(niche_slug, ad_archive_id, hook_type, hook_0_3s, core_angle,
                     framework_structure, offer_detected, taxonomy_json, transcript)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(niche_slug, ad_archive_id) DO UPDATE SET hook_type=excluded.hook_type,
                     hook_0_3s=excluded.hook_0_3s, core_angle=excluded.core_angle,
                     framework_structure=excluded.framework_structure, offer_detected=excluded.offer_detected,
                     taxonomy_json=excluded.taxonomy_json, transcript=excluded.transcript""",
                (niche_slug, ad_id, ai.get("hook_type") or "", hook, ai.get("core_angle") or "",
                 ai.get("framework_structure") or "", ai.get("offer_detected") or "",
                 json.dumps(ai.get("taxonomy") or {}, ensure_ascii=False), (tr.get("full_text") or "").strip()),
            )
            n += 1
            if hook:
                row = conn.execute("SELECT format FROM ads WHERE niche_slug=? AND ad_archive_id=?", (niche_slug, ad_id)).fetchone()
                cur = conn.execute(
                    """INSERT OR IGNORE INTO hooks(niche_slug, source, concept_id, angle, format, text, evidence_ref,
                         ad_archive_id, status, performance_json) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (niche_slug, "competitor", "", ai.get("core_angle") or "", (row["format"] if row else "") or "",
                     hook, f"ad:{ad_id}", ad_id, "observed", "{}"))
                hooks += cur.rowcount
    return {"teardowns": n, "hooks_new": hooks, **rows.stats()}


def _quote_key(q: Any) -> str:
    text = q.get("text") if isinstance(q, dict) else q
    return _norm(text) if isinstance(text, str) else json.dumps(q, ensure_ascii=False, sort_keys=True, default=str)


def ingest_objections_json(conn: sqlite3.Connection, niche_slug: str, path: str | Path) -> dict[str, Any]:
    """Ingesta ``objections.json`` (``{"objections":[{category, objection_label, count, quotes, suggested_ad_angle}]}``).
    Clave de fusion: (nicho, category, label efectivo = objection_label o, si falta, category); ``source`` no
    forma parte de la clave. Re-ingestar fusiona citas (union deduplicada) y el conteo se guarda por fuente
    (``source_counts_json``): ``count`` = suma por fuente, idempotente."""
    data = _load_json(path)
    items = _as_list(data.get("objections", []) if isinstance(data, dict) else data)
    source = str((data.get("source") if isinstance(data, dict) else "") or "").strip()
    upsert_niche(conn, niche_slug)
    n = 0
    with _Rows(conn) as rows:
        for i, ob in enumerate(items):
            if not isinstance(ob, dict):
                rows.skip(i, f"se esperaba un objeto, llego {type(ob).__name__}")
                continue
            cat = str(ob.get("category") or "").strip()
            label = str(ob.get("objection_label") or ob.get("label") or "").strip() or cat
            if not label:
                rows.skip(i, "sin category ni objection_label")
                continue
            raw_q = ob.get("quotes")
            quotes = [raw_q] if isinstance(raw_q, str) else _as_list(raw_q)
            angle = ob.get("suggested_ad_angle") or ob.get("suggested_angle") or ""
            cnt = _int(ob.get("count"), len(quotes)) or 0
            with rows.row(i):
                cur = conn.execute("SELECT * FROM objections WHERE niche_slug=? AND category=? AND label=?",
                                   (niche_slug, cat, label)).fetchone()
                if cur is None:
                    conn.execute(
                        """INSERT INTO objections(niche_slug, category, label, count, quotes_json, suggested_angle, source,
                             source_counts_json) VALUES(?,?,?,?,?,?,?,?)""",
                        (niche_slug, cat, label, cnt, json.dumps(quotes, ensure_ascii=False), angle, source,
                         json.dumps({source: cnt}, ensure_ascii=False)))
                else:
                    try:
                        old_q = _as_list(json.loads(cur["quotes_json"] or "[]"))
                    except ValueError:
                        old_q = []
                    seen = {_quote_key(q) for q in old_q}
                    merged = list(old_q)
                    for q in quotes:
                        k = _quote_key(q)
                        if k not in seen:
                            seen.add(k)
                            merged.append(q)
                    try:
                        sc = json.loads(cur["source_counts_json"] or "null")
                    except ValueError:
                        sc = None
                    if not isinstance(sc, dict):  # fila previa a esta columna
                        sc = {cur["source"] or "": cur["count"] or 0}
                    sc[source] = cnt
                    srcs = [x for x in (cur["source"] or "").split(", ") if x]
                    if source and source not in srcs:
                        srcs.append(source)
                    conn.execute("UPDATE objections SET count=?, quotes_json=?, suggested_angle=?, source=?, source_counts_json=? WHERE id=?",
                                 (sum(int(v or 0) for v in sc.values()), json.dumps(merged, ensure_ascii=False),
                                  angle or cur["suggested_angle"] or "", ", ".join(srcs),
                                  json.dumps(sc, ensure_ascii=False), cur["id"]))
                n += 1
    return {"objections": n, **rows.stats()}


def ingest_radar_json(conn: sqlite3.Connection, niche_slug: str, path: str | Path) -> dict[str, Any]:
    """Ingesta ``radar.json`` (pain-hunter): ``posts`` -> ``pains``. source='reddit:<subreddit>'.
    ``quote`` = cita del post (o el titulo si no hay); ``title`` se guarda aparte. Score = upvotes."""
    data = _load_json(path)
    posts = _as_list(data.get("posts", []) if isinstance(data, dict) else data)
    upsert_niche(conn, niche_slug)
    ts = now_iso()
    n = new = 0
    with _Rows(conn) as rows:
        for i, p in enumerate(posts):
            if not isinstance(p, dict):
                rows.skip(i, f"se esperaba un objeto, llego {type(p).__name__}")
                continue
            url = (p.get("url") or "").strip() or (f"radar:{p.get('id')}" if p.get("id") else "")
            if not url:
                continue
            title = p.get("title") or ""
            quote = (p.get("quote") or "").strip() or title
            existed = conn.execute("SELECT 1 FROM pains WHERE niche_slug=? AND url=?", (niche_slug, url)).fetchone()
            conn.execute(
                """INSERT INTO pains(niche_slug, source, quote, url, score, title, comments, date, first_seen, last_seen)
                   VALUES(?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(niche_slug, url) DO UPDATE SET source=excluded.source, quote=excluded.quote,
                     score=excluded.score, title=excluded.title, comments=excluded.comments, date=excluded.date,
                     last_seen=excluded.last_seen""",
                (niche_slug, f"reddit:{p.get('subreddit') or ''}".rstrip(":"), quote, url, _float(p.get("score")),
                 title, _int(p.get("comments")), p.get("date") or "", ts, ts))
            n += 1
            new += 0 if existed else 1
    return {"pains": n, "pains_new": new, **rows.stats()}


# --------------------------------------------------------------------------- consultas

def niche_summary(conn: sqlite3.Connection, slug: str) -> dict[str, Any]:
    """Conteos por tabla para el nicho. ``counts`` incluye snapshots/offers/events via landings."""
    row = conn.execute("SELECT * FROM niches WHERE slug=?", (slug,)).fetchone()
    counts: dict[str, int] = {}
    for t in COUNT_TABLES:
        if t == "landing_snapshots":
            q = "SELECT COUNT(*) FROM landing_snapshots s JOIN landings l ON l.id=s.landing_id WHERE l.niche_slug=?"
        elif t in ("observed_offers", "change_events"):
            q = f"SELECT COUNT(*) FROM {t} x JOIN landings l ON l.id=x.landing_id WHERE l.niche_slug=?"
        else:
            q = f"SELECT COUNT(*) FROM {t} WHERE niche_slug=?"
        counts[t] = conn.execute(q, (slug,)).fetchone()[0]
    return {"niche": slug, "exists": row is not None, "name": row["name"] if row else None,
            "country": row["country"] if row else None, "language": row["language"] if row else None,
            "counts": counts}


def niche_corpus(conn: sqlite3.Connection, slug: str) -> dict[str, Any]:
    """Textos citables del nicho, cada item ``{"text": str, "ref": dict}`` con ref
    ``{"kind", "id", "field", ...}``. Listas: ads (title/body), pains (quote y title), objections
    (citas), offers (promise de observed_offers), transcripts (ad_teardowns.transcript y hook)."""
    ads, pains, objs, offers, trs = [], [], [], [], []
    for r in conn.execute("SELECT ad_archive_id, title, body, link_url FROM ads WHERE niche_slug=?", (slug,)):
        for f in ("body", "title"):
            if (r[f] or "").strip():
                ads.append({"text": r[f], "ref": {"kind": "ad", "id": r["ad_archive_id"], "field": f, "url": r["link_url"]}})
    for r in conn.execute("SELECT id, quote, title, url FROM pains WHERE niche_slug=?", (slug,)):
        for f in ("quote", "title"):
            if (r[f] or "").strip():
                pains.append({"text": r[f], "ref": {"kind": "pain", "id": r["id"], "field": f, "url": r["url"]}})
    for r in conn.execute("SELECT id, category, label, quotes_json FROM objections WHERE niche_slug=?", (slug,)):
        try:
            quotes = json.loads(r["quotes_json"] or "[]")
        except ValueError:
            quotes = []
        for i, q in enumerate(quotes):
            text = q.get("text") if isinstance(q, dict) else q
            if isinstance(text, str) and text.strip():
                objs.append({"text": text, "ref": {"kind": "objection", "id": r["id"], "field": f"quotes[{i}]",
                                                   "category": r["category"],
                                                   "url": q.get("url", "") if isinstance(q, dict) else ""}})
    for r in conn.execute(
            """SELECT o.id, o.promise, l.canonical_url FROM observed_offers o JOIN landings l ON l.id=o.landing_id
               WHERE l.niche_slug=?""", (slug,)):
        if (r["promise"] or "").strip():
            offers.append({"text": r["promise"], "ref": {"kind": "offer", "id": r["id"], "field": "promise", "url": r["canonical_url"]}})
    for r in conn.execute("SELECT ad_archive_id, hook_0_3s, transcript FROM ad_teardowns WHERE niche_slug=?", (slug,)):
        for f in ("transcript", "hook_0_3s"):
            if (r[f] or "").strip():
                trs.append({"text": r[f], "ref": {"kind": "transcript", "id": r["ad_archive_id"], "field": f}})
    return {"niche": slug, "ads": ads, "pains": pains, "objections": objs, "offers": offers, "transcripts": trs}


_QUOTE_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "«": '"', "»": '"'})


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", str(s)).translate(_QUOTE_MAP).casefold()
    return re.sub(r"\s+", " ", s).strip()


def find_quote(corpus: dict[str, Any], quote: str) -> dict[str, Any] | None:
    """Devuelve el ``ref`` del primer item del corpus cuyo texto contiene ``quote`` como substring
    literal tras normalizar (espacios colapsados, mayusculas, comillas tipograficas). No quita
    acentos ni puntuacion. Citas vacias -> None."""
    q = _norm(quote or "")
    if not q:
        return None
    for key, items in corpus.items():
        if not isinstance(items, list):
            continue
        for it in items:
            if q in _norm(it.get("text", "")):
                return it["ref"]
    return None


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="intel.db: ingesta y resumen")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest")
    ing.add_argument("--niche", required=True)
    ing.add_argument("--name"), ing.add_argument("--country"), ing.add_argument("--language")
    ing.add_argument("--ads-json"), ing.add_argument("--teardowns-json")
    ing.add_argument("--objections-json"), ing.add_argument("--radar-json")
    ing.add_argument("--db")
    sm = sub.add_parser("summary")
    sm.add_argument("--niche", required=True)
    sm.add_argument("--db")
    a = ap.parse_args(argv)
    conn = connect(a.db)
    try:
        if a.cmd == "summary":
            print(json.dumps(niche_summary(conn, a.niche), ensure_ascii=False, indent=2))
            return 0
        upsert_niche(conn, a.niche, a.name, a.country, a.language)
        out: dict[str, Any] = {}
        for key, fn, p in (("ads", ingest_ads_json, a.ads_json), ("teardowns", ingest_teardowns_json, a.teardowns_json),
                           ("objections", ingest_objections_json, a.objections_json), ("radar", ingest_radar_json, a.radar_json)):
            if p:
                out[key] = fn(conn, a.niche, p)
        out["summary"] = niche_summary(conn, a.niche)["counts"]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
