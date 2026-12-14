#!/usr/bin/env python3
"""Servidor de webhook de ventas (M6-P4). Recibe datos de fuera: la seguridad manda.

API publica:
    make_server(db, info_cfg, host=None, port=None, secrets=None, adapter_loader=None) -> ThreadingHTTPServer
    serve(db, info_cfg, host=None, port=None) -> None      (bloquea hasta Ctrl+C)

Reglas:
  * Escucha en 127.0.0.1 por defecto. Una direccion no local solo se acepta si el operador la pasa por el
    parametro ``host`` (la configuracion sola no la expone).
  * Sin ningun secreto en el entorno (HOTMART_HOTTOK / GUMROAD_PING_SECRET) no arranca: no hay modo sin firma.
  * ``POST /webhook/<plataforma>`` es la unica ruta; otros metodos dan 405 y otras rutas 404.
  * Cuerpo mayor a ``sales.webhook.max_body_bytes`` -> 413 (no se lee). Firma invalida -> 401 y el evento solo
    queda en ``sales_events`` con ``signature_ok=0``; no toca ``sales``. Cuerpo malformado -> 400.
  * Cualquier otro fallo -> 500 sin tumbar el proceso. Repetir un evento da 200 sin duplicar.
  * Ni el secreto, ni la query (Gumroad lleva el secreto ahi), ni datos personales se escriben en logs ni en respuestas.

Los adaptadores reciben ``headers`` (nombres originales y en minuscula) mas dos entradas extra para Gumroad:
``:query`` (query string cruda) y ``x-query-k`` (valor del parametro ``k``).
"""
from __future__ import annotations

import ipaddress
import json
import os
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sales_core  # noqa: E402
from info_config import val  # noqa: E402
from common import now_iso  # noqa: E402

ROUTE_PREFIX = "/webhook/"


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def configured_secrets(env: Any = None) -> dict[str, str]:
    env = os.environ if env is None else env
    return {p: env[name] for p, name in sales_core.SECRET_ENV.items() if env.get(name)}


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # estado inyectado por make_server
    db_path: str
    info_cfg: dict
    secrets: dict
    adapter_loader: Callable[[str], Any]
    max_body: int
    log_invalid: bool


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"
    timeout = 10  # corta conexiones lentas (slowloris)
    server_version = "ventas-webhook"
    sys_version = ""

    # -- logs: solo metodo, ruta sin query y estado
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
        pass

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        path = urlsplit(self.path).path if isinstance(self.path, str) else "?"
        sys.stderr.write(f"[webhook] {self.command} {path[:80]} -> {code}\n")

    def _reply(self, status: int, obj: dict, extra: dict | None = None, close: bool = False) -> None:
        body = _json_bytes(obj)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if close:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _method_not_allowed(self) -> None:
        try:
            self._reply(405, {"ok": False, "error": "metodo no permitido"}, {"Allow": "POST"}, close=True)
        except Exception:
            self.close_connection = True

    do_GET = do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

    def _headers_for_adapter(self, query: str) -> dict:
        out: dict[str, str] = {}
        for k, v in self.headers.items():
            out[k] = v
            out[k.lower()] = v
        out[":query"] = query
        k_vals = parse_qs(query).get("k", [])
        out["x-query-k"] = k_vals[0] if k_vals else ""
        return out

    def do_POST(self) -> None:
        try:
            self._handle_post()
        except Exception as exc:  # nunca tumbar el proceso; el detalle no sale al cliente
            sys.stderr.write(f"[webhook] error interno: {type(exc).__name__}\n")
            try:
                self._reply(500, {"ok": False, "error": "error interno"}, close=True)
            except Exception:
                self.close_connection = True

    def _handle_post(self) -> None:
        srv = self.server
        parts = urlsplit(self.path)
        if not parts.path.startswith(ROUTE_PREFIX):
            return self._reply(404, {"ok": False, "error": "ruta desconocida"}, close=True)
        platform = parts.path[len(ROUTE_PREFIX):].strip("/").lower()
        secret = srv.secrets.get(platform)
        if platform not in sales_core.ADAPTERS or not secret:
            return self._reply(404, {"ok": False, "error": "plataforma no configurada"}, close=True)
        raw_len = self.headers.get("Content-Length")
        if raw_len is None or not raw_len.strip().isdigit():
            return self._reply(400, {"ok": False, "error": "Content-Length requerido"}, close=True)
        length = int(raw_len)
        if length > srv.max_body:
            return self._reply(413, {"ok": False, "error": "cuerpo demasiado grande"}, close=True)
        raw = self.rfile.read(length)
        if len(raw) != length:
            return self._reply(400, {"ok": False, "error": "cuerpo incompleto"}, close=True)
        try:
            adapter = srv.adapter_loader(platform)
        except Exception:
            return self._reply(503, {"ok": False, "error": "adaptador no disponible"}, close=True)
        headers = self._headers_for_adapter(parts.query)
        verified = bool(adapter.verify(headers, raw, secret))
        if not verified:
            # nada de lo que llega sin firma valida se interpreta ni se guarda; con log_invalid solo queda un rastro minimo
            if srv.log_invalid:
                self._log_rejected(srv, platform, length)
            return self._reply(401, {"ok": False, "error": "firma invalida"})
        try:
            events = adapter.parse(raw, headers, srv.info_cfg)
        except Exception:  # JSON/form malformado o campos ilegibles
            return self._reply(400, {"ok": False, "error": "cuerpo malformado"})
        res = self._ingest(srv, events or [], platform, signature_ok=True)
        status = 400 if (res["errors"] and not res["new"] and not res["duplicates"]) else 200
        self._reply(status, {"ok": status == 200, "new": res["new"], "duplicates": res["duplicates"],
                             "ignored": res["ignored"], "errors": res["errors"]})

    @staticmethod
    def _log_rejected(srv: _Server, platform: str, size: int) -> None:
        """Rastro de un evento rechazado: solo plataforma, hora y tamaño; nunca el cuerpo ni identificadores del emisor."""
        import uuid
        conn = sqlite3.connect(srv.db_path, timeout=4)
        try:
            conn.execute(
                "INSERT INTO sales_events(platform, event_id, event_type, received_at, signature_ok, source, raw_redacted_json) "
                "VALUES(?,?,?,?,?,?,?)",
                (platform, f"rechazado-{uuid.uuid4().hex}", "rechazado", now_iso(), 0, f"webhook:{platform}",
                 json.dumps({"size_bytes": int(size)}, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _ingest(srv: _Server, events: list, platform: str, signature_ok: bool) -> dict:
        conn = sqlite3.connect(srv.db_path, timeout=4)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            return sales_core.ingest_events(conn, events, srv.info_cfg, f"webhook:{platform}", signature_ok)
        finally:
            conn.close()


def make_server(db: str | Path, info_cfg: dict, host: str | None = None, port: int | None = None,
                secrets: dict | None = None, adapter_loader: Callable[[str], Any] | None = None) -> _Server:
    """Crea el servidor sin arrancarlo (``serve_forever`` lo arranca). ``secrets`` por defecto sale del entorno."""
    secrets = configured_secrets() if secrets is None else {p: s for p, s in secrets.items() if s}
    if not secrets:
        raise RuntimeError("sin secreto configurado: definir HOTMART_HOTTOK o GUMROAD_PING_SECRET; "
                           "el servidor no tiene modo sin firma")
    if host is None:
        host = str(val(info_cfg, "sales.webhook.host", "127.0.0.1"))
        if not _is_loopback(host):
            raise ValueError("la configuracion no puede exponer el servidor: pasar host explicito por parametro")
    if port is None:
        port = int(val(info_cfg, "sales.webhook.port", 8091))
    import intel_db  # perezoso: abre y migra la base una vez
    intel_db.connect(db).close()
    srv = _Server((host, int(port)), _Handler)
    srv.db_path = str(db)
    srv.info_cfg = info_cfg
    srv.secrets = secrets
    srv.adapter_loader = adapter_loader or sales_core.load_adapter
    srv.max_body = int(val(info_cfg, "sales.webhook.max_body_bytes", 1000000))
    srv.log_invalid = bool(val(info_cfg, "sales.webhook.log_invalid", False))
    return srv


def serve(db: str | Path, info_cfg: dict, host: str | None = None, port: int | None = None) -> None:
    srv = make_server(db, info_cfg, host, port)
    addr, bound = srv.server_address[:2]
    if not _is_loopback(str(addr)):
        sys.stderr.write(f"[webhook] AVISO: escuchando en {addr}, accesible desde fuera de este equipo\n")
    sys.stderr.write(f"[webhook] escuchando en {addr}:{bound} (plataformas: {', '.join(sorted(srv.secrets))})\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    import argparse
    from info_config import load_info_config
    ap = argparse.ArgumentParser(description="Servidor de webhook de ventas (Hotmart / Gumroad)")
    ap.add_argument("--db", required=True)
    ap.add_argument("--host", default=None, help="por defecto 127.0.0.1; una direccion publica es decision explicita")
    ap.add_argument("--port", type=int, default=None)
    a = ap.parse_args()
    try:
        serve(a.db, load_info_config(), a.host, a.port)
    except (RuntimeError, ValueError) as e:
        sys.exit(f"No arranca: {e}")
