#!/usr/bin/env python3
"""Tests de meta_insights (script plano con assert). Sin red real: httpx.MockTransport con los JSON de fixtures/info/insights."""
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intel_db  # noqa: E402
import meta_insights as mi  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_meta_insights"
INS = HERE / "fixtures" / "info" / "insights"
TOKEN = "EAAB_token_secreto_123"
ACC = "act_000000001"
P1 = json.loads((INS / "insights_p1.json").read_text(encoding="utf-8"))
P2 = json.loads((INS / "insights_p2.json").read_text(encoding="utf-8"))
ACCOUNT = json.loads((INS / "account.json").read_text(encoding="utf-8"))
CFG = load_info_config()
os.environ.pop("META_GRAPH_API_VERSION", None)


class Fake:
    """Transporte simulado que registra todas las peticiones y responde como Graph."""

    def __init__(self, fail_first=0, fail_status=429, fail_body=None, next_url=None):
        self.requests = []
        self.fail_first, self.fail_status, self.fail_body, self.next_url = fail_first, fail_status, fail_body, next_url
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        self.requests.append(request)
        assert request.method == "GET", f"metodo no permitido: {request.method}"
        if self.fail_first > 0:
            self.fail_first -= 1
            return httpx.Response(self.fail_status, json=self.fail_body or {"error": {"code": 17, "message": "limite"}})
        url = urlparse(str(request.url))
        q = parse_qs(url.query)
        assert q["access_token"] == [TOKEN]
        if url.path.endswith("/insights"):
            if q.get("after") == ["CURSOR2"]:
                return httpx.Response(200, json=P2)
            page = json.loads(json.dumps(P1))
            nxt = self.next_url or f"https://graph.facebook.com/v27.0/{ACC}/insights?after=CURSOR2&limit=500&access_token={TOKEN}"
            page["paging"] = {"next": nxt}
            return httpx.Response(200, json=page)
        if url.path.endswith("/ads"):
            return httpx.Response(200, json={"data": [
                {"id": "940000001", "name": "Kit boda [A1]", "effective_status": "ACTIVE", "adset_id": "930000001",
                 "campaign_id": "950000001"},
                {"id": "940000099", "name": "Sin spend [A9]", "effective_status": "DISAPPROVED",
                 "ad_review_feedback": {"global": {"X": "motivo"}}}]})
        if url.path.endswith(ACC):
            return httpx.Response(200, json=ACCOUNT)
        return httpx.Response(404, json={"error": {"code": 100, "message": "no existe"}})


def no_sleep_list():
    waits = []
    return waits, waits.append


def main() -> int:
    # --- solo lectura: el codigo no contiene escrituras y el transporte falla ante cualquier metodo distinto de GET
    src = (HERE / "meta_insights.py").read_text(encoding="utf-8")
    for bad in ('.po' + 'st(', '"PO' + 'ST"', "'PO" + "ST'", '.de' + 'lete(', '.pu' + 't(', '.pat' + 'ch(', "ads_manage" + "ment", "/ad" + "sets",
                "requests"):
        assert bad not in src, f"patron prohibido en meta_insights.py: {bad}"
    assert 'client.request("GET"' in src and src.count("client.request(") == 1
    public = [n for n in dir(mi) if not n.startswith("_") and callable(getattr(mi, n))]
    assert not [n for n in public if n.lower().startswith(("create", "update", "delete", "pause", "post", "set_"))], public

    # --- dos paginas se unen; todas las peticiones son GET; URL con version, time_increment y ventana
    fk = Fake()
    rows = mi.fetch_insights(ACC, TOKEN, "2026-12-01", "2026-12-14", CFG, transport=fk.transport)
    assert len(rows) == len(P1["data"]) + len(P2["data"]) == 28, len(rows)
    assert len(fk.requests) == 2 and all(r.method == "GET" for r in fk.requests)
    u = str(fk.requests[0].url)
    assert "/v27.0/" in u and "time_increment=1" in u and "7d_click" in u and "level=ad" in u and "1d_view" in u
    assert "7d_view" not in u and "28d_view" not in u
    assert "inline_link_clicks" in u and "video_thruplay_watched_actions" in u
    assert parse_qs(urlparse(u).query)["time_range"] == ['{"since":"2026-12-01","until":"2026-12-14"}']

    # --- la version se puede cambiar por entorno
    os.environ["META_GRAPH_API_VERSION"] = "v99.0"
    fk2 = Fake()
    try:
        mi.fetch_account(ACC, TOKEN, CFG, transport=fk2.transport)
        assert "/v99.0/" in str(fk2.requests[0].url)
    finally:
        os.environ.pop("META_GRAPH_API_VERSION", None)

    # --- el transporte rechaza cualquier metodo que no sea GET (la prueba de fuego del cliente)
    def strict(request):
        if request.method != "GET":
            raise AssertionError(f"escritura prohibida: {request.method}")
        return httpx.Response(200, json={"data": []})
    assert mi.get(f"{ACC}/insights", {"level": "ad"}, TOKEN, CFG, transport=httpx.MockTransport(strict)) == {"data": []}

    # --- pagina siguiente en otro host: no se sigue y el token no sale
    evil = Fake(next_url="https://evil.example.com/steal?after=1")
    try:
        mi.fetch_insights(ACC, TOKEN, "2026-12-01", "2026-12-14", CFG, transport=evil.transport)
        raise AssertionError("debio rechazar el host ajeno")
    except mi.GraphError as exc:
        assert "host" in exc.message and TOKEN not in exc.message
    assert len(evil.requests) == 1 and all(r.url.host == "graph.facebook.com" for r in evil.requests)
    for hostile in ("http://graph.facebook.com/v27.0/x", "https://graph.facebook.com.evil.com/x", "https://user@graph.facebook.com/x"):
        assert not mi._is_next_url_safe(hostile), hostile
    assert mi._is_next_url_safe("https://graph.facebook.com/v27.0/x?after=1")

    # --- 429, 429, 200: 3 llamadas y espera exponencial inyectada
    waits, sleep = no_sleep_list()
    fk = Fake(fail_first=2, fail_status=429, fail_body={})
    acc = mi.fetch_account(ACC, TOKEN, CFG, transport=fk.transport, sleep=sleep)
    assert len(fk.requests) == 3 and waits == [2.0, 4.0], (len(fk.requests), waits)
    assert acc["currency"] == "MXN"
    # codigo 17 de Graph (HTTP 400) tambien reintenta; si se agota el limite, falla sin el token
    waits, sleep = no_sleep_list()
    fk = Fake(fail_first=99, fail_status=400, fail_body={"error": {"code": 613, "message": f"x access_token={TOKEN}"}})
    try:
        mi.fetch_account(ACC, TOKEN, CFG, transport=fk.transport, sleep=sleep)
        raise AssertionError("debio agotar los reintentos")
    except mi.GraphError as exc:
        assert exc.code == 613 and TOKEN not in str(exc) and TOKEN not in exc.message
    assert len(fk.requests) == 6 and len(waits) == 5  # max_retries = 5

    # --- 190: GraphError, sin el token ni en el mensaje ni en la excepcion encadenada
    fk = Fake(fail_first=1, fail_status=400, fail_body={"error": {"code": 190, "message": f"Invalid OAuth access_token={TOKEN}"}})
    try:
        mi.fetch_account(ACC, TOKEN, CFG, transport=fk.transport)
        raise AssertionError("debio lanzar GraphError")
    except mi.GraphError as exc:
        assert exc.code == 190 and "vencido o inválido" in exc.message and TOKEN not in repr(exc) and TOKEN not in str(exc)
    assert len(fk.requests) == 1  # 190 no se reintenta
    # permiso
    fk = Fake(fail_first=1, fail_status=403, fail_body={"error": {"code": 200, "message": "x"}})
    try:
        mi.fetch_ads(ACC, TOKEN, CFG, transport=fk.transport)
        raise AssertionError
    except mi.GraphError as exc:
        assert "ads_read" in exc.message

    # --- error de red: el mensaje no filtra el token
    def boom(request):
        raise httpx.ConnectError(f"fallo {request.url}", request=request)
    try:
        mi.get(ACC, {}, TOKEN, CFG, transport=httpx.MockTransport(boom))
        raise AssertionError
    except mi.GraphError as exc:
        assert TOKEN not in str(exc) and exc.__cause__ is None and exc.__suppress_context__
    assert TOKEN not in mi.redact(f"https://x/?access_token={TOKEN}&a=1", TOKEN) and "a=1" in mi.redact(f"?access_token={TOKEN}&a=1")

    # --- credenciales solo del entorno
    for k in ("META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"):
        os.environ.pop(k, None)
    try:
        mi.credentials()
        raise AssertionError
    except mi.GraphError as exc:
        assert "META_ACCESS_TOKEN" in exc.message

    # --- fetch_to_db: filas con source='graph', sin token en la base
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    os.environ["META_ACCESS_TOKEN"], os.environ["META_AD_ACCOUNT_ID"] = TOKEN, "000000001"
    conn = intel_db.connect(TMP / "t.db") if hasattr(intel_db, "connect") else None
    try:
        from info_schema import init_info_schema
        fk = Fake()
        res = mi.fetch_to_db(conn, CFG, transport=fk.transport, since="2026-12-01", until="2026-12-14")
        assert res["rows"] == 28 and res["ads"] >= 1 and res["currency"] == "MXN", res
        assert all(r.method == "GET" for r in fk.requests)
        n = conn.execute("SELECT COUNT(*) FROM ad_daily_metrics WHERE source='graph'").fetchone()[0]
        assert n == 28, n
        assert conn.execute("SELECT COUNT(*) FROM ad_daily_metrics WHERE source!='graph'").fetchone()[0] == 0
        mi.fetch_to_db(conn, CFG, transport=Fake().transport, since="2026-12-01", until="2026-12-14")
        assert conn.execute("SELECT COUNT(*) FROM ad_daily_metrics").fetchone()[0] == 28  # idempotente
        a = conn.execute("SELECT currency, timezone_name FROM ad_accounts WHERE account_id=?", (ACC,)).fetchone()
        assert tuple(a) == ("MXN", "America/Mexico_City")
        dis = conn.execute("SELECT effective_status, review_feedback_json, asset_code FROM ad_entities WHERE ad_id='940000099'").fetchone()
        assert dis[0] == "DISAPPROVED" and "motivo" in dis[1] and dis[2] == "A9", tuple(dis)
        dump = "\n".join(conn.iterdump())
        assert TOKEN not in dump
        # rango por defecto: termina ayer (zona de la cuenta) y cubre lookback_days
        fk = Fake()
        res = mi.fetch_to_db(conn, CFG, transport=fk.transport)
        q = json.loads(parse_qs(urlparse(str([r for r in fk.requests if r.url.path.endswith("/insights")][0].url)).query)["time_range"][0])
        assert q["since"] < q["until"] and res["until"] == q["until"]
    finally:
        conn.close()
        shutil.rmtree(TMP, ignore_errors=True)
        for k in ("META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"):
            os.environ.pop(k, None)

    print("[PASS] meta_insights: solo GET, paginacion con host validado, reintentos, token redactado, fetch_to_db source=graph")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
