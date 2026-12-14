#!/usr/bin/env python3
"""Esquema de infoproductos (M0-P1): tablas nuevas y columnas extra sobre intel.db.

``init_info_schema(conn)`` es idempotente; la invoca ``intel_db.init_schema`` al final.
Solo suma tablas y columnas, asi que las bases existentes migran solas.
"""

from __future__ import annotations

import sqlite3

INFO_SCHEMA = """
CREATE TABLE IF NOT EXISTS info_detected(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT NOT NULL, product_key TEXT NOT NULL, competitor_id INTEGER,
  landing_id INTEGER, ad_ids_json TEXT, source_country TEXT, language TEXT, checkout_platform TEXT, checkout_url TEXT,
  is_infoproduct INTEGER, infoproduct_confidence REAL, format TEXT, promise TEXT, price_amount REAL, price_currency TEXT,
  guarantee_days INTEGER, order_bump TEXT, upsell TEXT, bonuses_json TEXT, syllabus_json TEXT, evidence_json TEXT,
  signals_json TEXT, status TEXT DEFAULT 'detectado', created_at TEXT, updated_at TEXT,
  UNIQUE(niche_slug, product_key));
CREATE TABLE IF NOT EXISTS info_estimates(
  id INTEGER PRIMARY KEY AUTOINCREMENT, detected_id INTEGER NOT NULL, estimated_at TEXT, signal TEXT, low REAL, high REAL,
  unit TEXT, method TEXT, source TEXT, confidence REAL, no_data_reason TEXT);
CREATE TABLE IF NOT EXISTS info_transfers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, detected_id INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT '', source_country TEXT,
  target_country TEXT NOT NULL DEFAULT '', target_language TEXT, target_industry TEXT NOT NULL DEFAULT '', dest_niche_slug TEXT, gap_json TEXT, gap_class TEXT, price_amount REAL,
  price_currency TEXT, price_json TEXT, promise_adapted TEXT, rank INTEGER, reasons_json TEXT,
  status TEXT DEFAULT 'propuesto', created_at TEXT,
  UNIQUE(detected_id, kind, target_country, target_industry));
CREATE TABLE IF NOT EXISTS info_products(
  id INTEGER PRIMARY KEY AUTOINCREMENT, transfer_id INTEGER, niche_slug TEXT, name TEXT, format TEXT, language TEXT,
  locale TEXT, lifecycle TEXT DEFAULT 'en_creacion', current_version_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS info_product_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, version INTEGER NOT NULL, outline_json TEXT,
  content_dir TEXT, files_json TEXT, originality_json TEXT, facts_json TEXT, qa_json TEXT, provenance_json TEXT,
  status TEXT DEFAULT 'generado', created_at TEXT,
  UNIQUE(product_id, version));
CREATE TABLE IF NOT EXISTS info_offers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, version_id INTEGER, niche_slug TEXT, platform TEXT,
  currency TEXT, price REAL, bump_name TEXT, bump_price REAL, upsell_name TEXT, upsell_price REAL, guarantee_days INTEGER,
  checkout_url TEXT, offer_json TEXT, lint_json TEXT, status TEXT DEFAULT 'borrador', created_at TEXT);
CREATE TABLE IF NOT EXISTS info_claims(
  id INTEGER PRIMARY KEY AUTOINCREMENT, offer_id INTEGER NOT NULL, kind TEXT, text TEXT, source TEXT, lint_json TEXT,
  UNIQUE(offer_id, text));
CREATE TABLE IF NOT EXISTS info_assets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, offer_id INTEGER, asset_code TEXT UNIQUE, kind TEXT, variant TEXT, path TEXT,
  sha256 TEXT, text_json TEXT, spec_json TEXT, lint_json TEXT, status TEXT DEFAULT 'borrador', created_at TEXT);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT, subject_type TEXT NOT NULL, subject_id INTEGER NOT NULL,
  gate TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL, status TEXT DEFAULT 'pendiente', requested_by TEXT,
  requested_at TEXT, decided_by TEXT, decided_at TEXT, note TEXT, simulated INTEGER DEFAULT 0,
  UNIQUE(subject_type, subject_id, gate, snapshot_sha256));
CREATE TABLE IF NOT EXISTS platform_products(
  platform TEXT NOT NULL, external_product_id TEXT NOT NULL, offer_id INTEGER, role TEXT,
  PRIMARY KEY(platform, external_product_id));
CREATE TABLE IF NOT EXISTS sales_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, event_id TEXT NOT NULL, transaction_id TEXT,
  event_type TEXT, external_product_id TEXT, amount REAL, currency TEXT, occurred_at TEXT, received_at TEXT,
  signature_ok INTEGER, source TEXT, raw_redacted_json TEXT,
  UNIQUE(platform, event_id));
CREATE TABLE IF NOT EXISTS sales(
  id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, transaction_id TEXT NOT NULL, role TEXT NOT NULL,
  offer_id INTEGER, external_product_id TEXT, gross REAL, fee REAL, currency TEXT, status TEXT, approved_at TEXT,
  refunded_at TEXT, buyer_hash TEXT, utm_content TEXT, simulated INTEGER DEFAULT 0,
  UNIQUE(platform, transaction_id, role));
CREATE TABLE IF NOT EXISTS ad_accounts(
  account_id TEXT PRIMARY KEY, name TEXT, currency TEXT, timezone_name TEXT, account_status TEXT, disable_reason TEXT,
  checked_at TEXT);
CREATE TABLE IF NOT EXISTS ad_entities(
  ad_id TEXT PRIMARY KEY, account_id TEXT, adset_id TEXT, campaign_id TEXT, name TEXT, effective_status TEXT,
  review_feedback_json TEXT, asset_code TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS ad_daily_metrics(
  account_id TEXT NOT NULL, ad_id TEXT NOT NULL, date TEXT NOT NULL, currency TEXT, spend REAL, impressions INTEGER,
  reach INTEGER, frequency REAL, link_clicks INTEGER, landing_page_views INTEGER, initiate_checkouts INTEGER,
  purchases INTEGER, purchase_value REAL, video_3s INTEGER, thruplays INTEGER, attribution_json TEXT, source TEXT,
  fetched_at TEXT,
  PRIMARY KEY(account_id, ad_id, date));
CREATE TABLE IF NOT EXISTS ad_recommendations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_date TEXT NOT NULL, ad_id TEXT NOT NULL, level TEXT, action TEXT,
  rule_id TEXT NOT NULL, reason TEXT, metrics_json TEXT, status TEXT DEFAULT 'pendiente', decision_id INTEGER,
  UNIQUE(run_date, ad_id, rule_id));
CREATE TABLE IF NOT EXISTS decisions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche_slug TEXT, subject_type TEXT, subject_id INTEGER, decision TEXT,
  decided_by TEXT, decided_at TEXT, why TEXT, lesson TEXT, lesson_scope TEXT, evidence_json TEXT,
  recommendation_id INTEGER, simulated INTEGER DEFAULT 0);
"""

# (tabla, columna, declaracion) sobre tablas existentes de intel_db
INFO_EXTRA_COLUMNS = [
    ("niches", "business_profile", "TEXT DEFAULT 'b2b'"),
    ("niches", "parent_slug", "TEXT"),
    ("experiments", "profile", "TEXT DEFAULT 'b2b'"),
    ("experiments", "funnel_type", "TEXT DEFAULT 'quiz'"),
    ("experiments", "info_offer_id", "INTEGER"),
]


def init_info_schema(conn: sqlite3.Connection) -> None:
    """Crea (si faltan) las tablas de infoproducto y agrega columnas a niches/experiments. Idempotente."""
    from intel_db import _ensure_column  # perezoso: intel_db importa este modulo desde init_schema

    conn.executescript(INFO_SCHEMA)
    for table, col, decl in INFO_EXTRA_COLUMNS:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if exists:
            _ensure_column(conn, table, col, decl)
    conn.commit()
