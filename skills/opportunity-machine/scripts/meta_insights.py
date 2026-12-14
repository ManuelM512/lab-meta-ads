#!/usr/bin/env python3
"""M8-P2 — Cliente Graph de SOLO LECTURA para insights, cuenta y anuncios de Meta.

Regla dura: Meta es solo lectura. Este modulo solo hace peticiones GET a endpoints de lectura
(``/act_<id>``, ``/act_<id>/ads``, ``/act_<id>/insights``). No hay ninguna funcion que cree, edite,
pause o borre campanas, conjuntos o anuncios, y basta el permiso ``ads_read``.

Credenciales: ``META_ACCESS_TOKEN`` y ``META_AD_ACCOUNT_ID`` solo del entorno. El token nunca se
imprime, no entra en los mensajes de error (se redacta) ni se guarda en la base.

Version de la API: ``META_GRAPH_API_VERSION`` (entorno) > ``audit.graph_api_version`` > ``v27.0``.
SIN CONFIRMAR contra una cuenta real: la version vigente, los nombres de ``action_type`` y que las
ventanas ``7d_click`` / ``1d_view`` sean las unicas disponibles (``7d_view`` y ``28d_view`` ya no
devuelven datos y no se piden). La moneda es la de la cuenta; nunca se asume dolar.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

GRAPH_HOST = "graph.facebook.com"
DEFAULT_VERSION = "v27.0"
RETRY_CODES = (4, 17, 32, 613)
INSIGHT_FIELDS = ["ad_id", "ad_name", "adset_id", "campaign_id", "spend", "impressions", "reach", "frequency",
                  "inline_link_clicks", "actions", "action_values", "video_thruplay_watched_actions"]
AD_FIELDS = ["id", "name", "effective_status", "adset_id", "campaign_id", "ad_review_feedback"]
ACCOUNT_FIELDS = ["id", "name", "currency", "timezone_name", "account_status", "disable_reason"]
_TOKEN_RE = re.compile(r"(access_token=)[^&\s\"']+", re.IGNORECASE)


class GraphError(Exception):
    """Error de la API de Meta o de transporte. El mensaje ya viene sin el token."""

    def __init__(self, message: str, code: int | None = None, subcode: int | None = None):
        super().__init__(message)
        self.code = code
        self.subcode = subcode
        self.message = message


def redact(text: Any, token: str | None = None) -> str:
    s = _TOKEN_RE.sub(r"\1[REDACTADO]", str(text))
    if token:
        s = s.replace(token, "[REDACTADO]")
    return s


def _val(info_cfg: dict | None, key: str, default: Any) -> Any:
    from info_config import val  # import perezoso: el modulo se puede importar sin la configuracion
    return val(info_cfg or {}, key, default)


def api_version(info_cfg: dict | None = None) -> str:
    return os.getenv("META_GRAPH_API_VERSION") or str(_val(info_cfg, "audit.graph_api_version", DEFAULT_VERSION))


def base_url(info_cfg: dict | None = None) -> str:
    return f"https://{GRAPH_HOST}/{api_version(info_cfg)}/"


def normalize_account_id(account_id: str) -> str:
    account_id = str(account_id).strip()
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def credentials() -> tuple[str, str]:
    token = os.getenv("META_ACCESS_TOKEN", "").strip()
    account = os.getenv("META_AD_ACCOUNT_ID", "").strip()
    if not token or not account:
        raise GraphError("faltan META_ACCESS_TOKEN y META_AD_ACCOUNT_ID en las variables de entorno")
    return token, normalize_account_id(account)


def _is_next_url_safe(url: str) -> bool:
    """La pagina siguiente debe ser https y del mismo host de la API: si no, el token no se envia."""
    p = urlparse(url)
    return p.scheme == "https" and (p.hostname or "").lower() == GRAPH_HOST and not p.username and p.port in (None, 443)


def _graph_error(status: int, body: Any, token: str) -> GraphError:
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        return GraphError(f"HTTP {status} de la API de Meta", code=status)
    code, sub = err.get("code"), err.get("error_subcode")
    if code == 190:
        msg = "token vencido o inválido (código 190)"
    elif code in (200, 10):
        msg = f"falta permiso ads_read (código {code})"
    else:
        msg = f"error de la API de Meta (código {code}): {redact(err.get('message', ''), token)[:300]}"
    return GraphError(msg, code=code, subcode=sub)


def _request(url: str, token: str, info_cfg: dict | None, transport: Any, sleep: Callable[[float], None]) -> dict:
    """GET con reintento acotado. ``url`` ya trae su query (sin token): el token se agrega aqui."""
    import httpx  # dependencia opcional del repo

    max_retries = int(_val(info_cfg, "audit.max_retries", 5))
    base_s = float(_val(info_cfg, "audit.backoff_base_s", 2))
    sep = "&" if "?" in url else "?"
    full = f"{url}{sep}{urlencode({'access_token': token})}"
    attempt = 0
    while True:
        try:
            with httpx.Client(transport=transport, timeout=30.0, follow_redirects=False) as client:
                resp = client.request("GET", full, headers={"User-Agent": "lab-meta-ads-audit/1.0"})
        except httpx.HTTPError as exc:
            raise GraphError(f"error de red consultando Meta: {redact(exc, token)[:200]}") from None
        try:
            body = resp.json()
        except ValueError:
            body = None
        if resp.status_code < 400 and isinstance(body, dict) and "error" not in body:
            return body
        err = _graph_error(resp.status_code, body, token)
        retryable = resp.status_code == 429 or err.code in RETRY_CODES
        if retryable and attempt < max_retries:
            sleep(base_s * (2 ** attempt))
            attempt += 1
            continue
        if retryable:
            err = GraphError(f"{err.message}; límite de tasa tras {max_retries} reintentos", err.code, err.subcode)
        raise err


def get(path: str, params: dict | None, token: str, info_cfg: dict | None = None, transport: Any = None,
        sleep: Callable[[float], None] | None = None) -> dict:
    """Unica puerta de salida: GET a ``<base>/<path>``. Devuelve el JSON de esa pagina."""
    query = urlencode({k: v for k, v in (params or {}).items() if v is not None})
    url = base_url(info_cfg) + path.lstrip("/") + (f"?{query}" if query else "")
    return _request(url, token, info_cfg, transport, sleep or time.sleep)


def _get_all(path: str, params: dict, token: str, info_cfg: dict | None, transport: Any,
             sleep: Callable[[float], None] | None) -> list[dict]:
    """Une todas las paginas siguiendo ``paging.next`` (solo si es del mismo host de la API)."""
    page = get(path, params, token, info_cfg, transport, sleep)
    out: list[dict] = list(page.get("data") or [])
    max_pages = int(_val(info_cfg, "audit.max_pages", 200))
    pages = 1
    while True:
        nxt = (page.get("paging") or {}).get("next")
        if not nxt:
            return out
        if not _is_next_url_safe(str(nxt)):
            raise GraphError("la página siguiente no pertenece al host de la API de Meta: no se sigue ni se envía el token")
        if pages >= max_pages:
            raise GraphError(f"más de {max_pages} páginas de resultados: se corta la lectura")
        p = urlparse(str(nxt))
        clean = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() != "access_token"]
        url = f"https://{GRAPH_HOST}{p.path}" + (f"?{urlencode(clean)}" if clean else "")
        page = _request(url, token, info_cfg, transport, sleep or time.sleep)
        out.extend(page.get("data") or [])
        pages += 1


def fetch_account(account_id: str, token: str, info_cfg: dict | None = None, transport: Any = None,
                  sleep: Callable[[float], None] | None = None) -> dict:
    data = get(normalize_account_id(account_id), {"fields": ",".join(ACCOUNT_FIELDS)}, token, info_cfg, transport, sleep)
    return {k: data.get(k) for k in ACCOUNT_FIELDS}


def fetch_ads(account_id: str, token: str, info_cfg: dict | None = None, transport: Any = None,
              sleep: Callable[[float], None] | None = None) -> list[dict]:
    params = {"fields": ",".join(AD_FIELDS), "limit": int(_val(info_cfg, "audit.page_limit", 500))}
    return _get_all(f"{normalize_account_id(account_id)}/ads", params, token, info_cfg, transport, sleep)


def fetch_insights(account_id: str, token: str, since: str, until: str, info_cfg: dict | None = None,
                   transport: Any = None, sleep: Callable[[float], None] | None = None,
                   extra_fields: tuple[str, ...] | list[str] = ()) -> list[dict]:
    fields = list(INSIGHT_FIELDS) + [f for f in extra_fields if f not in INSIGHT_FIELDS]
    windows = list(_val(info_cfg, "audit.attribution_windows", ["7d_click", "1d_view"]) or [])
    params = {
        "level": "ad", "time_increment": 1, "fields": ",".join(fields),
        "time_range": json.dumps({"since": since, "until": until}, separators=(",", ":")),
        "action_attribution_windows": json.dumps(windows, separators=(",", ":")),
        "limit": int(_val(info_cfg, "audit.page_limit", 500)),
    }
    return _get_all(f"{normalize_account_id(account_id)}/insights", params, token, info_cfg, transport, sleep)


def account_today(tz_name: str | None) -> dt.date:
    try:
        from zoneinfo import ZoneInfo
        if tz_name:
            return dt.datetime.now(ZoneInfo(tz_name)).date()
    except Exception:  # noqa: BLE001 - zona desconocida o sin tzdata
        pass
    return dt.datetime.now(dt.timezone.utc).date()


def _upsert_entities(conn: sqlite3.Connection, account_id: str, ads: list[dict]) -> int:
    from ad_audit import parse_asset_code  # import perezoso
    from common import now_iso
    ts = now_iso()
    n = 0
    for ad in ads:
        ad_id = str(ad.get("id") or "")
        if not ad_id:
            continue
        feedback = ad.get("ad_review_feedback")
        conn.execute(
            """INSERT INTO ad_entities(ad_id, account_id, adset_id, campaign_id, name, effective_status,
                 review_feedback_json, asset_code, updated_at) VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(ad_id) DO UPDATE SET account_id=excluded.account_id,
                 adset_id=COALESCE(excluded.adset_id, adset_id), campaign_id=COALESCE(excluded.campaign_id, campaign_id),
                 name=COALESCE(excluded.name, name), effective_status=excluded.effective_status,
                 review_feedback_json=excluded.review_feedback_json,
                 asset_code=COALESCE(excluded.asset_code, asset_code), updated_at=excluded.updated_at""",
            (ad_id, account_id, ad.get("adset_id"), ad.get("campaign_id"), ad.get("name"), ad.get("effective_status"),
             json.dumps(feedback, ensure_ascii=False) if feedback else None, parse_asset_code(ad.get("name") or ""), ts))
        n += 1
    conn.commit()
    return n


def fetch_to_db(conn: sqlite3.Connection, info_cfg: dict | None = None, transport: Any = None,
                since: str | None = None, until: str | None = None,
                sleep: Callable[[float], None] | None = None) -> dict:
    """Lee cuenta, anuncios e insights en vivo y los guarda con ``source='graph'``.

    Reutiliza ``ad_audit.load_insights`` (misma normalizacion y upsert que con un fixture).
    """
    from ad_audit import load_insights  # import perezoso

    token, account_id = credentials()
    account = fetch_account(account_id, token, info_cfg, transport, sleep)
    ads = fetch_ads(account_id, token, info_cfg, transport, sleep)
    if not until:
        today = account_today(account.get("timezone_name"))
        last = today - dt.timedelta(days=1) if _val(info_cfg, "audit.exclude_today", True) else today
        until = last.isoformat()
    if not since:
        lookback = int(_val(info_cfg, "audit.lookback_days", 14))
        since = (dt.date.fromisoformat(until) - dt.timedelta(days=max(lookback, 1) - 1)).isoformat()
    rows = fetch_insights(account_id, token, since, until, info_cfg, transport, sleep)
    status_by_ad = {str(a.get("id")): a.get("effective_status") for a in ads}
    for r in rows:
        r.setdefault("effective_status", status_by_ad.get(str(r.get("ad_id"))))
    account = dict(account, id=account.get("id") or account_id)

    with tempfile.TemporaryDirectory(prefix="meta_insights_") as tmp:
        acc_path, rows_path = Path(tmp) / "account.json", Path(tmp) / "insights.json"
        acc_path.write_text(json.dumps(account, ensure_ascii=False), encoding="utf-8")
        rows_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        loaded = load_insights(conn, [acc_path, rows_path], info_cfg or {}, source="graph")
    entities = _upsert_entities(conn, str(account["id"]), ads)
    return dict(loaded, ads_listed=entities, since=since, until=until, currency=account.get("currency"))
