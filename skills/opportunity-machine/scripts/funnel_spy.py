#!/usr/bin/env python3
"""Build 08 - funnel_spy: captura las landings de los competidores y extrae la oferta observada.

API publica:
    spy_niche(conn, niche_slug, cfg, max_landings=8, provider="auto", render="auto", delay_s=2.0,
              save_html=True) -> dict
    spy_url(conn, niche_slug, url, cfg=None, provider="auto", render="auto", delay_s=2.0,
            save_html=True) -> dict
    extract_deterministic(html) -> dict       (capa 1, sin red ni IA)
    verify_llm_fields(raw, page_text) -> (fields, rejected)   (capa 2: verifica citas por codigo)
    skip_reason(url) -> str | None            (destinos que no son landing)
    write_funnel_report(conn, niche_slug, summary=None, reports_dir=None) -> Path
    EXTRACTOR_VERSION

    destination_type(url) -> str              ("web"|"whatsapp"|"social"|"app_store"|"sin_destino")

Resumen devuelto: {"niche", "fetched", "unchanged", "reextracted", "skipped": {motivo: n},
"skipped_items": [{url, competitor, reason}], "errors", "error_items": [{url, competitor, reason}],
"offers", "changes", "destinations": {web, whatsapp, social, app_store, sin_destino} (todas las landings
del nicho), "ads_sin_link", "warnings", "items": [...]}.

Claves de cfg opcionales (cfg.get con default): funnel_timeout_s (20), funnel_max_bytes (3000000),
funnel_llm_chars (12000), funnel_min_text_chars (400), funnel_ai_timeout_s (90),
funnel_user_agent, funnel_data_dir (override de intel-data/<slug>/ para tests),
funnel_deadline_s (60: tope total por landing), funnel_robots_max_bytes (500000),
funnel_allow_private_hosts (False: SOLO PARA TESTS; permite hosts loopback/privados. Por defecto se
bloquean loopback, privados, link-local y reservados con motivo "internal").

Anti SSRF / DNS rebinding: por cada request httpx (landing, cada salto de redirect, robots.txt) se resuelve el
host una vez, se validan TODAS las IPs y se conecta a esa IP exacta (Host original + SNI/certificado del nombre).
Sin cache de veredictos. En Playwright Chromium no resuelve DNS ni conecta (host-resolver-rules NOTFOUND): todo
http/https pasa por ese mismo cliente de IP fijada via context.route + fulfill (ver _render_playwright).

Reglas: sin login, sin formularios, respeta robots.txt, pausa por dominio. Los redirects se siguen a mano
(max 5) validando esquema, host interno, dominio social y robots en cada salto. Nada inventado: toda cita
del LLM debe ser substring del texto de la pagina Y ligar el valor (texto: tokens del valor dentro de la
cita; numeros: igualdad numerica con un numero de la cita) o el campo pasa a not_found.
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import ipaddress
import json
import re
import socket
import sqlite3
import sys
import time
import unicodedata
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai  # noqa: E402
import common  # noqa: E402
import intel_db  # noqa: E402
from common import REPO_ROOT, now_iso  # noqa: E402

EXTRACTOR_VERSION = "funnel-1.0"
NOT_FOUND = "not_found"
DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")

FIELDS = ["promise", "price_amount", "price_currency", "billing", "guarantee_type", "guarantee_days",
          "bonuses", "urgency", "order_bump", "upsell", "cta", "target_avatar"]
DIFF_FIELDS = ["price_amount", "price_currency", "billing", "guarantee_type", "guarantee_days",
               "urgency", "promise", "cta"]

# ----------------------------------------------------------------------------- skip de destinos

_SKIP_DOMAINS = {
    "social": ["facebook.com", "fb.com", "fb.me", "fb.watch", "instagram.com", "tiktok.com", "twitter.com",
               "x.com", "youtube.com", "youtu.be", "linkedin.com"],
    "messaging": ["messenger.com", "m.me", "wa.me", "api.whatsapp.com", "whatsapp.com", "t.me", "telegram.me"],
    "app_store": ["play.google.com", "apps.apple.com", "itunes.apple.com", "apple.co"],
    "link_in_bio": ["linktr.ee", "linktree.com", "beacons.ai", "bio.link"],
    "shortener": ["bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "lnkd.in", "rebrand.ly",
                  "cutt.ly", "shorturl.at"],
}


def _ip_blocked(ip: Any) -> bool:
    if getattr(ip, "ipv4_mapped", None) is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


def _resolve_host(host: str) -> list[str]:
    """Resuelve ``host`` a sus IPs (sin duplicados, en orden). Unico punto de DNS del modulo (los tests lo
    monkeypatchean para simular rebinding). Lanza OSError/UnicodeError si no resuelve."""
    out: list[str] = []
    for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM):
        ip = str(info[4][0]).split("%")[0]
        if ip not in out:
            out.append(ip)
    return out


def _is_local_name(host: str) -> bool:
    return host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".localdomain"))


def resolve_public_ips(host: str, allow_private: bool = False) -> list[str]:
    """Resuelve ``host`` UNA vez y devuelve sus IPs validadas. Si alguna IP es loopback/privada/link-local/
    reservada/multicast/no especificada (o el nombre es local) lanza ``_Blocked("internal")``, salvo
    ``allow_private`` (solo tests). El llamador debe conectar UNICAMENTE a estas IPs: nunca se guarda un
    veredicto "host permitido" sin IP, asi un rebinding DNS posterior no puede cambiar el destino."""
    host = (host or "").strip().strip("[]").lower().rstrip(".")
    if not host:
        raise _Blocked("invalid_url")
    if _is_local_name(host) and not allow_private:
        raise _Blocked("internal")
    try:
        ips = [str(ipaddress.ip_address(host.split("%")[0]))]
    except ValueError:
        ips = _resolve_host(host)
    if not ips:
        raise OSError(f"sin direcciones para {host}")
    if not allow_private:
        for ip in ips:
            try:
                if _ip_blocked(ipaddress.ip_address(ip)):
                    raise _Blocked("internal")
            except ValueError:
                raise _Blocked("internal") from None
    return ips


def is_internal_host(host: str) -> bool:
    """True si ``host`` es o resuelve (alguna de sus IPs) a loopback/privada/link-local/reservada. Host que no
    resuelve -> False (el fetch fallara por su cuenta). Sin cache: cada llamada resuelve de nuevo. Es solo un
    filtro rapido; la proteccion real es ``resolve_public_ips`` + conexion a la IP fijada en ``_Session``."""
    try:
        resolve_public_ips(host)
        return False
    except _Blocked as blk:
        return blk.reason == "internal"
    except (OSError, UnicodeError):
        return False


def skip_reason(url: str, allow_private: bool = False) -> str | None:
    """Motivo por el que ``url`` no es una landing analizable, o None si lo es. ``allow_private`` (solo tests)
    desactiva el bloqueo de hosts internos."""
    try:
        p = urlsplit((url or "").strip())
        host = p.hostname
    except ValueError:
        return "invalid_url"
    if p.scheme.lower() not in ("http", "https") or not host:
        return "scheme"
    host = host.lower()
    for reason, doms in _SKIP_DOMAINS.items():
        for d in doms:
            if host == d or host.endswith("." + d):
                return reason
    if not allow_private and is_internal_host(host):
        return "internal"
    return None


_WHATSAPP_HOSTS = ("wa.me", "api.whatsapp.com", "whatsapp.com", "web.whatsapp.com", "chat.whatsapp.com")


def destination_type(url: str) -> str:
    """Tipo de destino de un anuncio/landing: web | whatsapp | social | app_store | sin_destino.
    WhatsApp es un dato del mercado (no un error); Messenger/Telegram cuentan como social."""
    u = (url or "").strip()
    if not u:
        return "sin_destino"
    canon = intel_db.canonicalize_url(u)
    if not canon:
        return "sin_destino"
    host = (urlsplit(canon).hostname or "").lower()
    if not host:
        return "sin_destino"
    if any(host == d or host.endswith("." + d) for d in _WHATSAPP_HOSTS):
        return "whatsapp"
    for reason, doms in _SKIP_DOMAINS.items():
        if any(host == d or host.endswith("." + d) for d in doms):
            if reason in ("social", "messaging"):
                return "social"
            if reason == "app_store":
                return "app_store"
    return "web"


# ----------------------------------------------------------------------------- parseo HTML

_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "title"}
_CHROME_TAGS = {"nav", "header", "footer"}
_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "tr", "td", "th", "table", "section", "article", "header",
               "footer", "nav", "main", "h1", "h2", "h3", "h4", "h5", "h6", "form", "button", "a", "span",
               "label", "dt", "dd", "blockquote", "hr"}
_ACTION_RE = re.compile(
    r"\b(prob\w*|prueba|empez\w*|empiez\w*|comenz\w*|comienz\w*|compr\w*|reserv\w*|solicit\w*|agend\w*|registr\w*|crear? (?:tu )?cuenta|"
    r"descarg\w*|demo|get started|start (?:now|free|for free|today|your|a trial)|try|buy|book\w*|sign ?up|request\w*|contrat\w*|suscrib\w*)\b", re.I)
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_CTA_CLASS_RE = re.compile(r"btn|button|cta", re.I)


def select_cta(ctas: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Primer CTA que sea boton (<button> o enlace con clase/rol de boton) con verbo de accion, sin telefono ni
    tel:/mailto:; los de nav/header/footer solo cuentan igual si cumplen todo lo anterior, pero van despues."""
    ok = []
    for c in ctas:
        href = (c.get("href") or "").lower()
        if href.startswith(("tel:", "mailto:")) or _PHONE_RE.search(c["text"]):
            continue
        if "?" in c["text"] or "¿" in c["text"] or not _ACTION_RE.search(c["text"]):
            continue
        if not (c["tag"] == "button" or _CTA_CLASS_RE.search(c.get("cls", "")) or c.get("role") == "button"):
            continue
        ok.append(c)
    ok.sort(key=lambda c: (c["chrome"], c["tag"] != "button"))
    return ok[0] if ok else None


def _collapse(s: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(s or "")).strip()


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.json_ld: list[str] = []
        self._ld_buf: list[str] | None = None
        self.h1: list[str] = []
        self._h1: list[str] | None = None
        self.ctas: list[dict[str, Any]] = []
        self._cta: dict[str, Any] | None = None
        self.chrome = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "script" and "ld+json" in a.get("type", "").lower():
            self._ld_buf = []
        if tag in _SKIP_TAGS:
            self.skip += 1
            return
        if tag in _BLOCK_TAGS:
            self.parts.append(" ")
        if tag in _CHROME_TAGS:
            self.chrome += 1
        if tag == "h1":
            self._h1 = []
        if tag in ("button", "a"):
            self._cta = {"tag": tag, "cls": a.get("class", ""), "role": a.get("role", ""),
                         "href": a.get("href", ""), "chrome": self.chrome > 0, "buf": []}
        if tag == "input" and a.get("type", "").lower() in ("submit", "button") and a.get("value"):
            self._add_cta(_collapse(a["value"]), {"tag": "button", "cls": "", "role": "", "href": "",
                                                  "chrome": self.chrome > 0})

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._ld_buf is not None:
            self.json_ld.append("".join(self._ld_buf))
            self._ld_buf = None
        if tag in _SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if tag in _BLOCK_TAGS:
            self.parts.append(" ")
        if tag in _CHROME_TAGS:
            self.chrome = max(0, self.chrome - 1)
        if tag == "h1" and self._h1 is not None:
            t = _collapse("".join(self._h1))
            if t:
                self.h1.append(t)
            self._h1 = None
        if tag in ("button", "a") and self._cta is not None and self._cta["tag"] == tag:
            text = _collapse("".join(self._cta["buf"]))
            c = self._cta
            self._cta = None
            if text and len(text) <= 80:
                self._add_cta(text, c)

    def _add_cta(self, text: str, meta: dict[str, Any]) -> None:
        if text and text not in [c["text"] for c in self.ctas]:
            self.ctas.append({"text": text, "tag": meta["tag"], "cls": meta.get("cls", ""),
                              "role": meta.get("role", ""), "href": meta.get("href", ""),
                              "chrome": bool(meta.get("chrome"))})

    def handle_data(self, data: str) -> None:
        if self._ld_buf is not None:
            self._ld_buf.append(data)
            return
        if self.skip:
            return
        self.parts.append(data)
        if self._h1 is not None:
            self._h1.append(data)
        if self._cta is not None:
            self._cta["buf"].append(data)


def parse_page(html: str) -> dict[str, Any]:
    p = _PageParser()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # noqa: BLE001  (HTML roto: nos quedamos con lo parseado)
        pass
    return {"text": _collapse("".join(p.parts)), "h1": p.h1, "ctas": p.ctas, "json_ld": p.json_ld}


def visible_text(html: str) -> str:
    return parse_page(html)["text"]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- capa 1: determinista

_NUM = r"(?:\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,]\d{1,2})?"
_CUR = r"(?:US\$|U\$S|USD|EUR|UYU|ARS|MXN|CLP|€|\$)"
_PRICE_RE = re.compile(
    rf"(?:(?<![A-Za-z])(?P<c1>{_CUR})\s?(?P<n1>{_NUM})(?![\d])|(?<![\d.,])(?P<n2>{_NUM})\s?(?P<c2>{_CUR})(?![A-Za-z]))")
_PERIOD_RE = re.compile(
    r"^\s*(?:/|\bpor\b|\bal\b|\bper\b|\bcada\b|\ba\b)?\s*(?P<p>mes(?:es)?|month|mo|a[nñ]o|year|yr|semana|week)\b", re.I)
_FROM_RE = re.compile(r"(desde|from|starting at|a partir de)\s*$", re.I)
_BILLING = {"mes": "monthly", "meses": "monthly", "month": "monthly", "mo": "monthly", "año": "yearly",
            "ano": "yearly", "year": "yearly", "yr": "yearly", "semana": "weekly", "week": "weekly"}
_ONE_TIME_RE = re.compile(r"pago [uú]nico|one[- ]time (?:payment|price|fee)|sin cuotas|lifetime", re.I)

_GUAR_WORDS = r"(?:garant[ií]a|garantizad[oa]|money[- ]back|devoluci[oó]n|reembolso|refund|satisfacci[oó]n|satisfaction)"
_GUAR_A = re.compile(rf"(?P<d>\d{{1,3}})[- ](?:d[ií]as?|days?)\s+(?:de\s+|of\s+)?(?:{_GUAR_WORDS})", re.I)
_GUAR_B = re.compile(rf"(?:{_GUAR_WORDS})[^.\d]{{0,50}}?(?P<d>\d{{1,3}})\s*(?:d[ií]as?|days?)", re.I)
_GUAR_ANY = re.compile(_GUAR_WORDS, re.I)
_FREE_TRIAL_RE = re.compile(
    r"prueba (?:gratis|gratuita)|(?:\d+|treinta|quince)[- ]d[ií]as? (?:de prueba|gratis)|free trial|"
    r"\d+[- ]day (?:free )?trial|try (?:it )?free|gratis (?:por|durante) \d+ d[ií]as", re.I)
_URGENCY_RE = re.compile(
    r"[uú]ltimas? \d+ (?:plazas|unidades|cupos)|(?:solo )?quedan \d+(?: \w+)?|oferta (?:termina|finaliza|v[aá]lida)[^.]{0,30}|"
    r"hasta el \d{1,2}(?: de [a-z]+)?|tiempo limitado|oferta limitada|cupos? limitados?|plazas? limitadas?|"
    r"termina hoy|[uú]ltimo d[ií]a|only \d+ (?:left|spots)|limited time|limited spots|ends (?:today|tonight|soon|in \d+)|"
    r"offer (?:ends|expires)[^.]{0,30}|hurry", re.I)
_BONUS_RE = re.compile(
    r"(?:bonus|bonos?|de regalo|de bonificaci[oó]n|free gift|bonuses|extra gratis|gratis:)[^.!?]{0,80}", re.I)
_BUMP_RE = re.compile(
    r"order bump|a[ñn]ade (?:a tu pedido|tambi[eé]n)[^.]{0,60}|agrega (?:a tu pedido|tambi[eé]n)[^.]{0,60}|"
    r"add (?:this )?to (?:my|your) order[^.]{0,60}|s[ií], quiero a[ñn]adir[^.]{0,60}", re.I)
_UPSELL_RE = re.compile(
    r"upsell|oferta [uú]nica[^.]{0,60}|one[- ]time offer[^.]{0,60}|mejora(?:r)? tu plan[^.]{0,40}|upgrade to[^.]{0,40}|"
    r"actualiza(?:r)? a[^.]{0,40}", re.I)


def parse_number(s: str) -> float | None:
    """'1.299,00' -> 1299.0; '1,299.00' -> 1299.0; '1.299' -> 1299.0; '9,99' -> 9.99."""
    s = (s or "").strip()
    if not re.fullmatch(r"[\d.,]+", s):
        return None
    last_dot, last_com = s.rfind("."), s.rfind(",")
    if last_dot >= 0 and last_com >= 0:
        dec = "." if last_dot > last_com else ","
        thou = "," if dec == "." else "."
        s = s.replace(thou, "").replace(dec, ".")
    elif last_dot >= 0 or last_com >= 0:
        sep = "." if last_dot >= 0 else ","
        parts = s.split(sep)
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            s = "".join(parts)  # separador de miles
        else:
            s = s.replace(sep, ".")
    try:
        return float(s)
    except ValueError:
        return None


def _norm_currency(c: Any) -> str | None:
    if c is None:
        return None
    s = str(c).strip()
    if not s:
        return None
    u = s.upper().replace(" ", "")
    if u in ("€", "EUR", "EURO", "EUROS"):
        return "EUR"
    if u in ("US$", "U$S", "USD", "DOLARES", "DOLLARS"):
        return "USD"
    return u if u == "$" else u[:8]


def _window(text: str, start: int, end: int, before: int = 20, after: int = 30) -> str:
    return text[max(0, start - before):min(len(text), end + after)].strip()


_PRICE_CTX_RE = re.compile(
    r"\bprecios?\b|\bplan(?:es)?\b|\bdesde\b|\btarifas?\b|\bpricing\b|starting at|\bfrom\b|\boferta\b|pago [uú]nico|one[- ]time|"
    r"por usuario|/\s?user|per user|mensual|anual|per month|per year|/\s?(?:mes|a[nñ]o|month|year)|al mes|por mes|"
    r"al a[nñ]o|por a[nñ]o", re.I)


def promote_price(cands: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Regla: promovibles = candidatos con periodo de cobro o contexto de pricing. Entre ellos: el menor con
    'desde'; si no hay, el importe mas repetido (empate: el primero en el texto). Si no hay, None."""
    prom = [c for c in cands if c["billing"] or _PRICE_CTX_RE.search(c["context"])]
    for c in cands:
        c["promoted"] = False
    if not prom:
        return None
    froms = [c for c in prom if c["from"]]
    if froms:
        best = min(froms, key=lambda c: c["amount"])
    else:
        counts: dict[float, int] = {}
        for c in prom:
            counts[c["amount"]] = counts.get(c["amount"], 0) + 1
        top = max(counts.values())
        best = next(c for c in prom if counts[c["amount"]] == top)
    best["promoted"] = True
    return best


def extract_prices(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in _PRICE_RE.finditer(text):
        raw_n = m.group("n1") or m.group("n2")
        cur = _norm_currency(m.group("c1") or m.group("c2"))
        amount = parse_number(raw_n)
        if amount is None or amount <= 0:
            continue
        pm = _PERIOD_RE.match(text[m.end():m.end() + 30])
        billing = _BILLING.get(pm.group("p").lower()) if pm else None
        out.append({
            "amount": amount, "currency": cur, "billing": billing,
            "from": bool(_FROM_RE.search(text[max(0, m.start() - 16):m.start()])),
            "evidence": _window(text, m.start(), m.end() + (pm.end() if pm else 0), 14, 12),
            "context": _window(text, m.start(), m.end(), 40, 40),
        })
    return out


_LD_MAX_NODES = 20000


def _walk_ld(node: Any, out: list[dict[str, Any]]) -> None:
    """Recorrido iterativo (pre-orden) del JSON-LD: sin recursion, con tope de nodos."""
    stack: list[Any] = [node]
    seen = 0
    while stack and seen < _LD_MAX_NODES:
        cur = stack.pop()
        seen += 1
        if isinstance(cur, list):
            stack.extend(reversed(cur))
        elif isinstance(cur, dict):
            t = cur.get("@type")
            types = t if isinstance(t, list) else [t]
            if any(x in ("Offer", "AggregateOffer") for x in types if isinstance(x, str)):
                price = cur.get("price", cur.get("lowPrice"))
                if price is not None and not isinstance(price, bool):
                    amt = parse_number(str(price).replace(" ", "")) if not isinstance(price, (int, float)) else float(price)
                    if amt is not None and amt > 0:
                        out.append({"type": "Offer", "price": amt, "currency": _norm_currency(cur.get("priceCurrency")),
                                    "name": cur.get("name") or ""})
            stack.extend(v for v in reversed(list(cur.values())) if isinstance(v, (dict, list)))


def parse_json_ld(blocks: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for b in blocks:
        try:
            _walk_ld(json.loads(b), out)
        except (ValueError, TypeError, RecursionError, MemoryError):
            continue
    return out


def _first(regex: re.Pattern[str], text: str, before: int = 0, after: int = 0) -> str | None:
    m = regex.search(text)
    return _window(text, m.start(), m.end(), before, after) if m else None


def extract_deterministic(html: str) -> dict[str, Any]:
    """Capa 1. Devuelve {"fields": {campo: {"value","evidence","source":"det"}} solo campos hallados,
    "price_candidates", "json_ld", "free_trial", "ctas", "text"}."""
    page = parse_page(html)
    text = page["text"]
    fields: dict[str, dict[str, Any]] = {}

    def put(name: str, value: Any, evidence: str | None, source: str = "det") -> None:
        if value not in (None, "", []):
            fields[name] = {"value": value, "evidence": evidence, "source": source}

    if page["h1"]:
        put("promise", page["h1"][0], page["h1"][0])

    prices = extract_prices(text)
    ld = parse_json_ld(page["json_ld"])
    if ld:
        o = ld[0]
        put("price_amount", o["price"], f"JSON-LD Offer price={o['price']:g} {o['currency'] or ''}".strip(), "jsonld")
        if o["currency"]:
            put("price_currency", o["currency"], f"JSON-LD priceCurrency={o['currency']}", "jsonld")
    chosen = promote_price(prices)
    if chosen:
        sc = "regex_context"
        if "price_amount" not in fields:
            put("price_amount", chosen["amount"], chosen["evidence"], sc)
        elif abs(fields["price_amount"]["value"] - chosen["amount"]) < 0.01:
            fields["price_amount"]["corroborated_by"] = sc
        if "price_currency" not in fields:
            put("price_currency", chosen["currency"], chosen["evidence"], sc)
        if chosen["billing"]:
            put("billing", chosen["billing"], chosen["evidence"], sc)
        elif _ONE_TIME_RE.search(chosen["context"]):
            put("billing", "one_time", _first(_ONE_TIME_RE, chosen["context"], 0, 0), sc)

    gm = _GUAR_A.search(text) or _GUAR_B.search(text)
    if gm:
        ev = _window(text, gm.start(), gm.end(), 0, 30)
        low = ev.lower()
        gtype = ("money_back" if re.search(r"money|devoluci|reembolso|refund", low)
                 else "satisfaction" if re.search(r"satisf", low) else "guarantee")
        put("guarantee_type", gtype, ev)
        put("guarantee_days", int(gm.group("d")), ev)
    else:
        gm2 = _GUAR_ANY.search(text)
        if gm2:
            low = _window(text, gm2.start(), gm2.end(), 20, 30).lower()
            gtype = ("money_back" if re.search(r"money|devoluci|reembolso|refund", low)
                     else "satisfaction" if re.search(r"satisf", low) else "guarantee")
            put("guarantee_type", gtype, _window(text, gm2.start(), gm2.end(), 20, 30))

    um = _URGENCY_RE.search(text)
    if um:
        put("urgency", um.group(0).strip(), _window(text, um.start(), um.end(), 0, 0))
    bonuses = []
    for bm in _BONUS_RE.finditer(text):
        ev = _window(text, bm.start(), bm.end(), 0, 0)
        if ev and ev not in [b["evidence"] for b in bonuses]:
            bonuses.append({"value": ev, "evidence": ev})
        if len(bonuses) >= 5:
            break
    put("bonuses", bonuses, None)
    bm_ = _BUMP_RE.search(text)
    if bm_:
        put("order_bump", bm_.group(0).strip(), bm_.group(0).strip())
    um_ = _UPSELL_RE.search(text)
    if um_:
        put("upsell", um_.group(0).strip(), um_.group(0).strip())
    cta = select_cta(page["ctas"])
    if cta:
        put("cta", cta["text"], cta["text"])

    ft = _first(_FREE_TRIAL_RE, text, 0, 20)
    return {"fields": fields, "price_candidates": sorted(prices, key=lambda c: not c["promoted"])[:15], "json_ld": ld, "free_trial": ft,
            "ctas": [c["text"] for c in page["ctas"][:12]], "text": text}


# ----------------------------------------------------------------------------- capa 2: LLM + verificacion

def _nq(s: Any) -> str:
    return intel_db._norm(str(s))  # noqa: SLF001  misma normalizacion que find_quote


def quote_in_text(quote: Any, norm_text: str) -> bool:
    q = _nq(quote)
    return bool(q) and q in norm_text


def _is_nf(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip().lower() in ("", NOT_FOUND, "null", "none"))


def build_prompt(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        head = int(max_chars * 0.7)
        text = text[:head] + " [...] " + text[-(max_chars - head):]
    return (
        "Eres un analista de ofertas. Del TEXTO de una landing extrae la oferta que se observa. "
        "Responde UNICAMENTE con un objeto JSON con estas claves: promise, price_amount, price_currency, "
        "billing (monthly|yearly|weekly|one_time), guarantee_type, guarantee_days, bonuses (lista), urgency, "
        "order_bump, upsell, cta, target_avatar. Cada clave (salvo bonuses) es {\"value\": ..., \"evidence\": "
        "\"cita LITERAL copiada del texto\"}; bonuses es una lista de {\"value\": ..., \"evidence\": ...}. "
        "Reglas: si algo no aparece en el texto, devuelve {\"value\": \"not_found\", \"evidence\": null}; "
        "NO infieras ni deduzcas; la cita debe estar copiada tal cual del texto, sin parafrasear; "
        "price_amount es un numero sin simbolo; guarantee_days es un entero.\n\nTEXTO:\n" + text
    )


_TEXT_FIELDS = {"promise", "urgency", "order_bump", "upsell", "cta", "target_avatar"}
_ENUM_BILLING = {"monthly", "yearly", "weekly", "one_time"}
_MIN_EVIDENCE_CHARS = 12
_MIN_EVIDENCE_WORDS = 3


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _tokens(s: Any) -> list[str]:
    return re.findall(r"\w+", _strip_accents(_nq(s)))


def _evidence_long_enough(evidence: Any) -> bool:
    n = _nq(evidence)
    return len(n) >= _MIN_EVIDENCE_CHARS or len(n.split()) >= _MIN_EVIDENCE_WORDS


def _numbers_in(text: str) -> list[float]:
    out = []
    for m in re.finditer(rf"(?<![\d.,]){_NUM}", text or ""):
        n = parse_number(m.group(0))
        if n is not None:
            out.append(n)
    return out


def _value_bound_to_evidence(name: str, value: Any, evidence: str) -> bool:
    """El valor debe ser la cita o una parafrasis minima contenida en ella (texto), o igual numericamente a un
    numero de la cita (numeros)."""
    toks = [t for t in _tokens(value) if len(t) >= 3] or _tokens(value)
    ev = set(_tokens(evidence))
    return bool(toks) and all(t in ev for t in toks)


def verify_llm_fields(raw: Any, page_text: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Verifica por codigo cada campo del LLM. La cita debe (a) ser substring (normalizado) del texto, (b) tener
    >=12 caracteres o >=3 palabras y (c) ligar el valor: campos de texto -> los tokens de contenido del valor
    estan en la cita; numeros -> igualdad numerica con un numero de la cita. Devuelve (campos verificados,
    nombres rechazados). Campos not_found o ausentes no cuentan como rechazados."""
    nt = _nq(page_text)
    fields: dict[str, dict[str, Any]] = {}
    rejected: list[str] = []
    if not isinstance(raw, dict):
        return fields, rejected

    def check(name: str, value: Any, evidence: Any) -> dict[str, Any] | None:
        if not _evidence_long_enough(evidence) or not quote_in_text(evidence, nt):
            return None
        ev = str(evidence).strip()
        if name == "price_amount":
            if isinstance(value, bool):
                return None
            amt = parse_number(str(value).replace(" ", "")) if not isinstance(value, (int, float)) else float(value)
            if amt is None or amt <= 0 or not any(abs(n - amt) < 0.01 for n in _numbers_in(ev)):
                return None
            value = amt
        elif name == "guarantee_days":
            if isinstance(value, bool):
                return None
            try:
                days = int(float(value))
            except (TypeError, ValueError):
                return None
            if days != float(value) or days <= 0 or not any(abs(n - days) < 0.01 for n in _numbers_in(ev)):
                return None
            value = days
        elif name == "price_currency":
            if not re.search(_CUR, ev, re.I):
                return None
            value = _norm_currency(value)
        elif name == "billing":
            value = str(value).strip().lower()
            if value not in _ENUM_BILLING:
                return None
        elif name in _TEXT_FIELDS:
            value = str(value).strip()
            if not _value_bound_to_evidence(name, value, ev):
                return None
        else:  # guarantee_type: categoria derivada de la cita
            value = str(value).strip()
        return {"value": value, "evidence": ev, "source": "llm"}

    for name in FIELDS:
        item = raw.get(name)
        if name == "bonuses":
            if isinstance(item, dict):
                item = [item]
            if not isinstance(item, list) or not item:
                continue
            good: list[dict[str, Any]] = []
            bad = False
            for b in item:
                if isinstance(b, dict) and _is_nf(b.get("value")):
                    continue
                if (isinstance(b, dict) and _evidence_long_enough(b.get("evidence")) and quote_in_text(b.get("evidence"), nt)
                        and _value_bound_to_evidence("bonuses", b.get("value"), str(b["evidence"]))):
                    good.append({"value": str(b.get("value")).strip(), "evidence": str(b["evidence"]).strip()})
                else:
                    bad = True
            if good:
                fields[name] = {"value": good, "evidence": None, "source": "llm"}
            if bad:
                rejected.append(name)
            continue
        if item is None:
            continue
        if isinstance(item, dict):
            value, evidence = item.get("value"), item.get("evidence")
        else:
            value, evidence = item, None
        if _is_nf(value):
            continue
        ok = check(name, value, evidence)
        if ok is None:
            rejected.append(name)
        else:
            fields[name] = ok
    return fields, rejected


def _same(name: str, a: Any, b: Any) -> bool:
    if name in ("price_amount",):
        try:
            return abs(float(a) - float(b)) < 0.01
        except (TypeError, ValueError):
            return False
    if name in ("guarantee_days",):
        return str(a) == str(b)
    if name == "bonuses":
        return bool(a) and bool(b)
    na, nb = _nq(a), _nq(b)
    return bool(na) and bool(nb) and (na == nb or na in nb or nb in na)


def merge_layers(det: dict[str, dict[str, Any]], llm: dict[str, dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int, int]:
    """Fusiona. Devuelve (campos, solapes, coincidencias). LLM verificado manda; el valor determinista
    discrepante queda en ``alt``. Excepcion: si la capa determinista viene de JSON-LD y el LLM discrepa,
    manda JSON-LD, el campo queda con ``conflict: True`` y el valor del LLM en ``alt``/``alt_evidence``."""
    out: dict[str, dict[str, Any]] = {}
    overlap = agree = 0
    for name in FIELDS:
        d, l = det.get(name), llm.get(name)
        if d and l:
            overlap += 1
            if _same(name, d["value"], l["value"]):
                agree += 1
                out[name] = {**l, "source": "both"}
            elif d.get("source") == "jsonld":
                out[name] = {**d, "conflict": True, "alt": l["value"], "alt_evidence": l.get("evidence"),
                             "alt_source": "llm"}
            else:
                out[name] = {**l, "alt": d["value"]}
        elif l:
            out[name] = dict(l)
        elif d:
            out[name] = dict(d)
        else:
            out[name] = {"value": NOT_FOUND, "evidence": None, "source": NOT_FOUND}
    return out, overlap, agree


def compute_confidence(fields: dict[str, dict[str, Any]], overlap: int, agree: int) -> float:
    found = sum(1 for f in fields.values() if f["source"] != NOT_FOUND and f.get("value") not in (None, [], ""))
    cov = min(1.0, found / 6.0)
    agree_ratio = agree / overlap if overlap else 0.0
    conf = 0.7 * cov + 0.3 * agree_ratio
    src = fields.get("price_amount", {}).get("source")
    if src == "regex_context":
        conf -= 0.1  # precio solo por contexto regex: menos fiable
    elif src in ("jsonld", "both"):
        conf += 0.05  # JSON-LD o coincidencia con la capa LLM
    conf -= 0.1 * min(3, sum(1 for f in fields.values() if f.get("conflict")))  # JSON-LD vs LLM discrepan
    return round(max(0.0, min(1.0, conf)), 2)


# ----------------------------------------------------------------------------- red

class _Blocked(Exception):
    """Salto/URL no permitido (interno, social, robots...). ``reason`` es el motivo de skip."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _DeadlineExceeded(Exception):
    pass


_REDIRECT_CODES = (301, 302, 303, 307, 308)


def _pin_target(url: str, host: str, ip: str) -> tuple[str, str, dict[str, Any]]:
    """(url_con_IP, cabecera Host, extensions) para conectar a la IP exacta ``ip`` conservando el nombre
    original en Host y, en https, en ``sni_hostname`` (SNI + verificacion del certificado). IPv6 con corchetes."""
    p = urlsplit(url)
    ip_netloc = f"[{ip}]" if ":" in ip else ip
    if p.port:
        ip_netloc += f":{p.port}"
    host_hdr = f"[{host}]" if ":" in host else host
    if p.port:
        host_hdr += f":{p.port}"
    ext: dict[str, Any] = {}
    if p.scheme.lower() == "https":
        ext["sni_hostname"] = host
    return p._replace(netloc=ip_netloc).geturl(), host_hdr, ext


_STRIP_RESP_HEADERS = {"content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"}


class _Session:
    def __init__(self, cfg: dict[str, Any], provider: str, render: str, delay_s: float, save_html: bool) -> None:
        import httpx  # noqa: PLC0415

        self.cfg = cfg
        self.provider = provider
        self.render = render
        self.delay_s = max(0.0, float(delay_s))
        self.save_html = save_html
        self.ua = cfg.get("funnel_user_agent", DEFAULT_UA)
        self.timeout = float(cfg.get("funnel_timeout_s", 20))
        self.max_bytes = int(cfg.get("funnel_max_bytes", 3_000_000))
        self.robots_max = int(cfg.get("funnel_robots_max_bytes", 500_000))
        self.deadline_s = float(cfg.get("funnel_deadline_s", 60))
        self.allow_private = bool(cfg.get("funnel_allow_private_hosts", False))  # SOLO tests
        self.max_redirects = 5
        self._deadline: float | None = None
        self.client = httpx.Client(follow_redirects=False, timeout=self.timeout,
                                   headers={"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                                            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"})
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last: dict[str, float] = {}
        self.notes: list[str] = []
        self.max_subresources = int(cfg.get("funnel_max_subresources", 150))
        self.pw_stats: dict[str, Any] = {}

    def close(self) -> None:
        self.client.close()

    def begin_landing(self) -> None:
        """Arranca el deadline total (red + render) de una landing."""
        self._deadline = time.monotonic() + self.deadline_s

    def check_deadline(self) -> None:
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise _DeadlineExceeded(f"deadline de {self.deadline_s:g}s excedido")

    def skip_reason(self, url: str) -> str | None:
        return skip_reason(url, allow_private=self.allow_private)

    def throttle(self, netloc: str) -> None:
        last = self._last.get(netloc)
        if last is not None and self.delay_s > 0:
            wait = self.delay_s - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last[netloc] = time.monotonic()

    def _attempt(self, url: str, host: str, ip: str, max_bytes: int, kind: str) -> tuple[Any, ...]:
        """Una conexion a la IP exacta ``ip`` (ya validada): URL con la IP en el netloc, cabecera Host con el
        nombre original y, en https, ``sni_hostname`` (SNI + verificacion del certificado contra el nombre).
        Devuelve ("redirect", url_nueva) o ("done", status, bytes, encoding, ctype)."""
        pinned, host_hdr, ext = _pin_target(url, host, ip)
        with self.client.stream("GET", pinned, headers={"Host": host_hdr}, extensions=ext) as r:
            loc = r.headers.get("location")
            if r.status_code in _REDIRECT_CODES and loc:
                return ("redirect", urljoin(url, loc))
            ctype = r.headers.get("content-type", "").lower()
            if kind == "page" and ctype and not any(t in ctype for t in ("html", "xml", "text/plain")):
                return ("done", r.status_code, b"", r.encoding, ctype)
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf.extend(chunk)
                if len(buf) >= max_bytes:
                    break
                self.check_deadline()
            return ("done", r.status_code, bytes(buf[:max_bytes]), r.encoding, ctype)

    def _request(self, url: str, max_bytes: int, kind: str) -> tuple[int, bytes, str, str | None, str]:
        """GET con redirects a mano (max 5). Cada salto valida esquema/dominio social (y, para paginas, robots),
        resuelve el host UNA vez, valida TODAS sus IPs y conecta a esa IP exacta (anti DNS rebinding); si el
        host tiene varias IPs validas se prueban en orden. Devuelve (status, bytes, url_final, encoding, ctype)."""
        import httpx  # noqa: PLC0415

        hops = 0
        while True:
            self.check_deadline()
            r0 = skip_reason(url, allow_private=True)  # esquema/dominios sociales; la red interna va por IP fijada
            if kind == "page":
                if r0:
                    raise _Blocked(r0 if hops == 0 else f"redirect_{r0}")
                if not self.robots_allowed(url):
                    raise _Blocked("robots")
            elif r0 in ("scheme", "invalid_url"):
                raise _Blocked(r0)
            host = (urlsplit(url).hostname or "").lower()
            ips = resolve_public_ips(host, self.allow_private)
            self.throttle(urlsplit(url).netloc)
            last_exc: Exception | None = None
            res: tuple[Any, ...] | None = None
            for ip in ips:
                try:
                    res = self._attempt(url, host, ip, max_bytes, kind)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # probar la siguiente IP validada
                    last_exc = exc
            if res is None:
                raise last_exc or RuntimeError("sin conexion")
            if res[0] == "redirect":
                hops += 1
                if hops > self.max_redirects:
                    raise RuntimeError("demasiados redirects")
                url = res[1]
                continue
            return res[1], res[2], url, res[3], res[4]

    def fetch_pinned(self, url: str, method: str, req_headers: dict[str, str],
                     max_bytes: int) -> tuple[int, dict[str, str], bytes]:
        """Una peticion GET/HEAD SIN seguir redirects, con la misma resolucion unica + validacion de todas las
        IPs + conexion a IP fijada que ``_request``. La usa el handler de Playwright. Devuelve (status,
        cabeceras sin las que dependen de la codificacion del cuerpo, cuerpo). Un cuerpo que supera
        ``max_bytes`` lanza ``_Blocked("too_large")`` (se aborta, no se trunca)."""
        import httpx  # noqa: PLC0415

        self.check_deadline()
        sp = urlsplit(url)
        if sp.scheme.lower() not in ("http", "https") or not sp.hostname:
            raise _Blocked("scheme")
        host = sp.hostname.lower()
        last_exc: Exception | None = None
        for ip in resolve_public_ips(host, self.allow_private):
            pinned, host_hdr, ext = _pin_target(url, host, ip)
            try:
                with self.client.stream(method, pinned, headers={**req_headers, "Host": host_hdr},
                                        extensions=ext) as r:
                    buf = bytearray()
                    if method != "HEAD":
                        for chunk in r.iter_bytes():
                            buf.extend(chunk)
                            if len(buf) > max_bytes:
                                raise _Blocked("too_large")
                            self.check_deadline()
                    hdrs = {k: v for k, v in r.headers.items() if k.lower() not in _STRIP_RESP_HEADERS}
                    return r.status_code, hdrs, bytes(buf)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exc = exc
        raise last_exc or RuntimeError("sin conexion")

    def robots_allowed(self, url: str) -> bool:
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                status, data, _u, enc, _c = self._request(origin + "/robots.txt", self.robots_max, "robots")
                if status in (401, 403):
                    rp.parse(["User-agent: *", "Disallow: /"])
                elif status >= 400:
                    rp = None  # sin robots.txt -> permitido
                else:
                    rp.parse(data.decode(enc or "utf-8", errors="replace").splitlines())
            except Exception:  # noqa: BLE001  (red caida: no bloquea, el fetch fallara solo si procede)
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        return True if rp is None else rp.can_fetch(self.ua, url) or rp.can_fetch("*", url)

    def fetch(self, url: str) -> tuple[int, str, str]:
        """Devuelve (status, html, final_url). Tope de bytes; solo texto/HTML. Lanza _Blocked si algun salto
        no esta permitido y _DeadlineExceeded si se agota el tiempo total."""
        status, data, final_url, enc, ctype = self._request(url, self.max_bytes, "page")
        if not data:
            return status, "", final_url
        try:
            html = data.decode("utf-8")
        except UnicodeDecodeError:
            html = data.decode(enc or "latin-1", errors="replace")
        return status, html, final_url


_PW_ARGS = ["--host-resolver-rules=MAP * ~NOTFOUND", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]


def _render_playwright(url: str, shot_path: Path, ua: str, timeout_s: float, allow_private: bool = False,
                       sess: "_Session | None" = None) -> str:
    """Renderiza con Chromium SIN que el navegador resuelva DNS ni abra conexiones: prevencion, no deteccion.
    (1) ``--host-resolver-rules=MAP * ~NOTFOUND``: ningun nombre resuelve dentro de Chromium; (2) service
    workers bloqueados; (3) ``context.route("**/*")`` atiende TODA peticion http/https con el cliente httpx
    de IP fijada (``_Session.fetch_pinned``: resuelve una vez, valida todas las IPs, Host + SNI originales,
    certificado verificado) y responde con ``route.fulfill``; los redirects se siguen DENTRO del handler (max 5, cada salto
    resuelve y valida de nuevo): Chromium 'fulfill' de un 3xx lo sigue por red real, que esta bloqueada, asi que no
    se puede delegar; consecuencia: ``page.url`` conserva la URL original; solo GET/HEAD (otros metodos se abortan: nunca se
    envian formularios); tope de bytes por respuesta, de subrecursos por landing y deadline total (lo que
    exceda se aborta); (4) WebSockets bloqueados con ``route_web_socket`` y URLs con IP literal interna
    abortadas en el handler. Estadisticas en ``sess.pw_stats`` ({"served", "aborted": {motivo: n}}).
    WebRTC: con ``_PW_ARGS`` un TURN/TCP a un puerto interno abre cero conexiones (test con control sin flags);
    STUN por UDP no se midio. No verificado: comportamiento con un proxy de entorno. ``allow_private`` es solo para tests."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  (import perezoso)

    own = sess is None
    if sess is None:
        sess = _Session({"funnel_allow_private_hosts": allow_private, "funnel_user_agent": ua,
                         "funnel_timeout_s": timeout_s}, "none", "httpx", 0, False)
        sess.begin_landing()
    stats: dict[str, Any] = {"served": 0, "aborted": {}}
    sess.pw_stats = stats
    allow = sess.allow_private

    def _abort(route: Any, reason: str) -> None:
        stats["aborted"][reason] = stats["aborted"].get(reason, 0) + 1
        try:
            route.abort("blockedbyclient")
        except Exception:  # noqa: BLE001
            pass

    def _handler(route: Any) -> None:
        req = route.request
        try:
            u = req.url
            scheme = urlsplit(u).scheme.lower()
            if scheme in ("data", "blob", "about"):
                route.continue_()  # sin red
                return
            if scheme not in ("http", "https"):
                return _abort(route, "scheme")
            if req.method.upper() not in ("GET", "HEAD"):
                return _abort(route, "method")
            if stats["served"] >= sess.max_subresources:
                return _abort(route, "max_subresources")
            hdrs = {k: v for k, v in req.headers.items() if k.lower() in ("accept", "accept-language", "referer")}
            for hop in range(sess.max_redirects + 1):  # redirects seguidos aqui, cada salto re-valida (ver docstring)
                status, rh, body = sess.fetch_pinned(u, req.method.upper(), hdrs, sess.max_bytes)
                loc = next((v for k, v in rh.items() if k.lower() == "location"), None)
                if status in _REDIRECT_CODES and loc:
                    u = urljoin(u, loc)
                    continue
                break
            else:
                return _abort(route, "redirects")
            stats["served"] += 1
            route.fulfill(status=status, headers=rh, body=body)
        except _Blocked as blk:
            _abort(route, blk.reason)
        except _DeadlineExceeded:
            _abort(route, "deadline")
        except Exception as exc:  # noqa: BLE001  (DNS, conexion, TLS...)
            _abort(route, f"error:{type(exc).__name__}")

    def _ws(ws: Any) -> None:
        stats["aborted"]["websocket"] = stats["aborted"].get("websocket", 0) + 1
        try:
            ws.close()
        except Exception:  # noqa: BLE001
            pass

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=_PW_ARGS)
            try:
                ctx = browser.new_context(user_agent=ua, viewport={"width": 1280, "height": 900},
                                          service_workers="block")
                ctx.route("**/*", _handler)
                ctx.route_web_socket("**/*", _ws)
                page = ctx.new_page()
                page.goto(url, wait_until="load", timeout=int(timeout_s * 1000))
                page.wait_for_timeout(1500)
                html = page.content()
                try:
                    page.screenshot(path=str(shot_path), full_page=True)
                except Exception:  # noqa: BLE001
                    pass
                return html
            finally:
                browser.close()
    finally:
        if own:
            sess.close()


# ----------------------------------------------------------------------------- persistencia

def _data_base(niche: str, cfg: dict[str, Any]) -> Path:
    override = cfg.get("funnel_data_dir")
    return Path(override) if override else common.data_dir(niche)


def _landing_dir(niche: str, cfg: dict[str, Any]) -> Path:
    d = _data_base(niche, cfg) / "landings"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rel(p: Path, base: Path | None = None) -> str:
    """Ruta relativa al directorio de datos del nicho (``base``); nunca una ruta absoluta de la maquina."""
    if base is not None:
        try:
            return str(p.resolve().relative_to(base.resolve())).replace("\\", "/")
        except ValueError:
            return p.name
    try:
        return str(p.resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return p.name


def _fmt(v: Any) -> str | None:
    if v is None or v == NOT_FOUND:
        return None
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _db_value(fields: dict[str, dict[str, Any]], name: str) -> Any:
    f = fields.get(name)
    if not f or f["source"] == NOT_FOUND:
        return None
    return f["value"]


def _ensure_landing(conn: sqlite3.Connection, niche: str, url: str) -> int | None:
    canon = intel_db.canonicalize_url(url)
    if not canon:
        return None
    intel_db.upsert_niche(conn, niche)
    row = conn.execute("SELECT id FROM landings WHERE niche_slug=? AND canonical_url=?", (niche, canon)).fetchone()
    if row:
        return int(row["id"])
    comp = conn.execute(
        "SELECT competitor_id FROM ads WHERE niche_slug=? AND landing_domain=? AND competitor_id IS NOT NULL LIMIT 1",
        (niche, intel_db.domain_of(canon))).fetchone()
    cur = conn.execute("INSERT INTO landings(niche_slug, competitor_id, url, canonical_url) VALUES(?,?,?,?)",
                       (niche, comp["competitor_id"] if comp else None, url, canon))
    conn.commit()
    return int(cur.lastrowid)


def _run_extraction(sess: _Session, html: str, text: str, notes: list[str], final_url: str) -> dict[str, Any]:
    """Capas 1 (determinista) + 2 (LLM verificado) + fusion. No toca la base de datos."""
    cfg = sess.cfg
    det = extract_deterministic(html)
    llm_fields: dict[str, dict[str, Any]] = {}
    rejected: list[str] = []
    llm_info: dict[str, Any] = {"used": False, "provider": "none", "error": None}
    if sess.provider != "none":
        res = ai.run_json(build_prompt(text, int(cfg.get("funnel_llm_chars", 12000))), tier="fast",
                          provider=sess.provider, timeout_s=int(cfg.get("funnel_ai_timeout_s", 90)))
        llm_info["provider"] = res.get("provider", "none")
        if res.get("ok"):
            llm_info["used"] = True
            data = res.get("data")
            if isinstance(data, list) and data and isinstance(data[0], dict):
                data = data[0]
            llm_fields, rejected = verify_llm_fields(data, text)
        else:
            llm_info["error"] = res.get("error")
            notes.append(f"LLM omitido: {str(res.get('error'))[:120]}")
    fields, overlap, agree = merge_layers(det["fields"], llm_fields)
    confidence = compute_confidence(fields, overlap, agree)
    extraction = {
        "extractor_version": EXTRACTOR_VERSION, "fields": fields, "rejected_fields": len(rejected),
        "rejected": rejected, "overlap": overlap, "agree": agree, "confidence": confidence,
        "conflicts": [k for k, v in fields.items() if v.get("conflict")],
        "price_candidates": det["price_candidates"], "json_ld": det["json_ld"], "free_trial": det["free_trial"], "ctas": det["ctas"],
        "llm": llm_info, "notes": notes, "final_url": final_url,
    }
    return {"fields": fields, "confidence": confidence, "extraction": extraction, "llm_info": llm_info,
            "rejected": rejected}


def _write_offer(conn: sqlite3.Connection, lid: int, sid: int, fields: dict[str, dict[str, Any]], confidence: float,
                 update: bool = False) -> dict[str, Any]:
    ev = {k: {"evidence": v.get("evidence"), "source": v["source"]} for k, v in fields.items()}
    bonuses = _db_value(fields, "bonuses")
    new_vals = {k: _db_value(fields, k) for k in FIELDS}
    params = (new_vals["promise"], new_vals["price_amount"], new_vals["price_currency"], new_vals["billing"],
              new_vals["guarantee_type"], new_vals["guarantee_days"],
              json.dumps(bonuses, ensure_ascii=False) if bonuses else None, new_vals["urgency"], new_vals["order_bump"],
              new_vals["upsell"], new_vals["cta"], json.dumps(ev, ensure_ascii=False), confidence)
    if update:
        cur = conn.execute(
            """UPDATE observed_offers SET promise=?, price_amount=?, price_currency=?, billing=?, guarantee_type=?,
               guarantee_days=?, bonuses_json=?, urgency=?, order_bump=?, upsell=?, cta=?, evidence_json=?,
               confidence=? WHERE snapshot_id=?""", params + (sid,))
        if cur.rowcount:
            return new_vals
    conn.execute(
        """INSERT INTO observed_offers(landing_id, snapshot_id, promise, price_amount, price_currency, billing,
           guarantee_type, guarantee_days, bonuses_json, urgency, order_bump, upsell, cta, evidence_json, confidence)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (lid, sid) + params)
    return new_vals


def _process_landing(conn: sqlite3.Connection, sess: _Session, niche: str, landing: sqlite3.Row) -> dict[str, Any]:
    cfg = sess.cfg
    lid = int(landing["id"])
    url = landing["canonical_url"]
    item: dict[str, Any] = {"landing_id": lid, "url": url, "competitor": _row_get(landing, "competitor")}
    reason = sess.skip_reason(url)
    if reason:
        return {**item, "status": "skipped", "reason": reason}
    try:
        status, html, final_url = sess.fetch(url)
    except _Blocked as blk:
        return {**item, "status": "skipped", "reason": blk.reason}
    except Exception as exc:  # noqa: BLE001
        return {**item, "status": "error", "reason": f"{type(exc).__name__}: {exc}"[:200]}
    r2 = sess.skip_reason(final_url)
    if r2:
        return {**item, "status": "skipped", "reason": r2 if r2 == "internal" else f"redirect_{r2}"}
    if status >= 400:
        return {**item, "status": "error", "reason": f"http {status}"}
    if not html.strip():
        return {**item, "status": "error", "reason": "contenido no HTML o vacio"}

    notes: list[str] = []
    shot_tmp: Path | None = None
    text = visible_text(html)
    want_pw = sess.render == "playwright" or (sess.render == "auto" and len(text) < int(cfg.get("funnel_min_text_chars", 400)))
    ldir: Path | None = None
    if want_pw:
        try:
            sess.check_deadline()
            ldir = _landing_dir(niche, cfg)
            shot_tmp = ldir / f"_pending-{lid}.png"
            rendered = _render_playwright(final_url, shot_tmp, sess.ua, sess.timeout, sess.allow_private, sess)
            if len(visible_text(rendered)) >= len(text):
                html, text = rendered, visible_text(rendered)
                notes.append("render=playwright")
                st_ = sess.pw_stats
                notes.append(f"playwright: {st_.get('served', 0)} servidas, abortadas {st_.get('aborted', {})}")
            else:
                notes.append("playwright no mejoro el texto")
        except _Blocked as blk:  # IP real interna / host interno: se descarta TODA la landing
            if shot_tmp is not None:
                shot_tmp.unlink(missing_ok=True)
            return {**item, "status": "skipped", "reason": blk.reason}
        except Exception as exc:  # noqa: BLE001  (no instalado / sin chromium / timeout)
            notes.append(f"playwright no disponible: {type(exc).__name__}: {str(exc)[:120]}")
            shot_tmp = None

    chash = content_hash(text)
    exists = conn.execute("SELECT id, extraction_json FROM landing_snapshots WHERE landing_id=? AND content_hash=? "
                          "ORDER BY id DESC LIMIT 1", (lid, chash)).fetchone()
    if exists:
        if shot_tmp and shot_tmp.exists():
            shot_tmp.unlink()
        sid0 = int(exists["id"])
        if sess.provider != "none":
            try:
                prev_ex = json.loads(exists["extraction_json"] or "{}")
            except ValueError:
                prev_ex = {}
            if not (prev_ex.get("llm") or {}).get("used"):
                # misma pagina, pero la capa LLM nunca se aplico: re-extraer sin crear snapshot nuevo
                res = _run_extraction(sess, html, text, notes, final_url)
                if res["llm_info"]["used"]:
                    conn.execute("UPDATE landing_snapshots SET provider=?, extraction_json=?, extractor_version=? WHERE id=?",
                                 (res["llm_info"]["provider"], json.dumps(res["extraction"], ensure_ascii=False),
                                  EXTRACTOR_VERSION, sid0))
                    new_vals = _write_offer(conn, lid, sid0, res["fields"], res["confidence"], update=True)
                    conn.commit()
                    return {**item, "status": "reextracted", "snapshot_id": sid0, "confidence": res["confidence"],
                            "rejected_fields": len(res["rejected"]), "notes": notes,
                            "offer": {k: new_vals[k] for k in FIELDS}}
        return {**item, "status": "unchanged", "snapshot_id": sid0, "notes": notes}

    # --- extraccion
    res = _run_extraction(sess, html, text, notes, final_url)
    fields, confidence, extraction, llm_info, rejected = (res["fields"], res["confidence"], res["extraction"],
                                                          res["llm_info"], res["rejected"])

    # --- archivos (rutas relativas al directorio de datos)
    html_path = shot_path = None
    if sess.save_html or (shot_tmp and shot_tmp.exists()):
        ldir = ldir or _landing_dir(niche, cfg)
    base = _data_base(niche, cfg)
    if sess.save_html and ldir:
        hp = ldir / f"{lid}-{chash[:12]}.html"
        hp.write_text(html, encoding="utf-8")
        html_path = _rel(hp, base)
    if shot_tmp and shot_tmp.exists() and ldir:
        sp = ldir / f"{lid}-{chash[:12]}.png"
        sp.unlink(missing_ok=True)
        shot_tmp.rename(sp)
        shot_path = _rel(sp, base)

    # --- snapshot + oferta + cambios: UNA transaccion (el wrapper hace rollback si algo falla)
    prev = conn.execute("SELECT * FROM observed_offers WHERE landing_id=? ORDER BY id DESC LIMIT 1", (lid,)).fetchone()
    cur = conn.execute(
        """INSERT INTO landing_snapshots(landing_id, captured_at, http_status, content_hash, html_path,
           screenshot_path, text_excerpt, extractor_version, provider, extraction_json) VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (lid, now_iso(), status, chash, html_path, shot_path, text[:600], EXTRACTOR_VERSION,
         llm_info["provider"] if llm_info["used"] else "det", json.dumps(extraction, ensure_ascii=False)))
    sid = int(cur.lastrowid)
    new_vals = _write_offer(conn, lid, sid, fields, confidence)

    changes: list[dict[str, Any]] = []
    if prev is not None:
        ts = now_iso()
        for f in DIFF_FIELDS:
            old, new = _fmt(prev[f]), _fmt(new_vals[f])
            if old != new:
                conn.execute("INSERT INTO change_events(landing_id, detected_at, field, old_value, new_value) VALUES(?,?,?,?,?)",
                             (lid, ts, f, old, new))
                changes.append({"field": f, "old": old, "new": new})
    conn.commit()
    return {**item, "status": "fetched", "snapshot_id": sid, "confidence": confidence, "changes": changes,
            "rejected_fields": len(rejected), "notes": notes,
            "offer": {k: new_vals[k] for k in FIELDS}}


def _row_get(row: Any, key: str) -> Any:
    try:
        return row[key]
    except (IndexError, KeyError):
        return None


def _safe_process(conn: sqlite3.Connection, sess: _Session, niche: str, landing: sqlite3.Row) -> dict[str, Any]:
    """Una landing hostil o rota no aborta la corrida: rollback y status=error."""
    sess.begin_landing()
    try:
        return _process_landing(conn, sess, niche, landing)
    except Exception as exc:  # noqa: BLE001  (incluye RecursionError)
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        return {"landing_id": _row_get(landing, "id"), "url": _row_get(landing, "canonical_url"),
                "competitor": _row_get(landing, "competitor"), "status": "error",
                "reason": f"{type(exc).__name__}: {exc}"[:200]}


# ----------------------------------------------------------------------------- API publica

DEST_TYPES = ("web", "whatsapp", "social", "app_store", "sin_destino")
PROVIDER_CHOICES = ["auto", "none", "claude-cli", "agy-cli", "gemini-api", "anthropic-api"]


def provider_warning(provider: str) -> str | None:
    """Aviso si el motor IA pedido no esta disponible (en vez de degradar en silencio)."""
    prov = (provider or "auto").strip().lower()
    if prov == "none":
        return None
    try:
        det = ai.detect()
    except Exception:  # noqa: BLE001
        det = {"preferred": "none", "available": {}}
    av = det.get("available") or {}
    if prov == "auto":
        if det.get("preferred", "none") == "none":
            return "provider=auto pero no hay motor IA (claude/agy CLI ni API key): solo capa determinista."
        return None
    ok = {"claude-cli": (av.get("claude_cli") or {}).get("installed"),
          "agy-cli": (av.get("agy_cli") or {}).get("installed"),
          "gemini-api": (av.get("gemini_api") or {}).get("configured"),
          "anthropic-api": (av.get("anthropic_api") or {}).get("configured")}
    if prov not in ok:
        return f"provider '{prov}' desconocido (validos: {', '.join(PROVIDER_CHOICES)}): la capa LLM se omitira."
    if not ok[prov]:
        return f"provider '{prov}' no disponible en esta maquina: la capa LLM se omitira (solo determinista)."
    return None


def _empty_summary(niche: str) -> dict[str, Any]:
    return {"niche": niche, "fetched": 0, "unchanged": 0, "reextracted": 0, "skipped": {}, "skipped_items": [],
            "errors": 0, "error_items": [], "offers": 0, "changes": 0,
            "destinations": {k: 0 for k in DEST_TYPES}, "ads_sin_link": 0, "warnings": [], "items": []}


def _tally(summary: dict[str, Any], res: dict[str, Any]) -> None:
    summary["items"].append(res)
    st = res["status"]
    entry = {"url": res.get("url"), "competitor": res.get("competitor"), "reason": res.get("reason")}
    if st == "fetched":
        summary["fetched"] += 1
        summary["offers"] += 1
        summary["changes"] += len(res.get("changes", []))
    elif st == "unchanged":
        summary["unchanged"] += 1
    elif st == "reextracted":
        summary["reextracted"] += 1
    elif st == "skipped":
        summary["skipped"][res["reason"]] = summary["skipped"].get(res["reason"], 0) + 1
        summary["skipped_items"].append(entry)
    else:
        summary["errors"] += 1
        summary["error_items"].append(entry)


_REL_RANK = {"relevant": 0, "unknown": 1, "irrelevant": 2}


def _select_landings(conn: sqlite3.Connection, niche: str) -> list[sqlite3.Row]:
    """Landings del nicho ordenadas: relevantes primero, luego unknown, luego irrelevantes; dentro de cada grupo,
    por anuncio mas longevo."""
    base = ("SELECT l.*, c.page_name AS competitor, {rel} AS relevance FROM landings l "
            "LEFT JOIN competitors c ON c.id=l.competitor_id WHERE l.niche_slug=?")
    try:
        rows = conn.execute(base.format(rel="COALESCE(c.relevance,'unknown')"), (niche,)).fetchall()
    except sqlite3.OperationalError:  # BD vieja sin columnas de relevancia
        rows = conn.execute(base.format(rel="'unknown'"), (niche,)).fetchall()
    days: dict[str, int] = {}
    for a in conn.execute("SELECT link_url, days_active FROM ads WHERE niche_slug=?", (niche,)):
        c = intel_db.canonicalize_url(a["link_url"] or "")
        if c:
            days[c] = max(days.get(c, 0), int(a["days_active"] or 0))
    return sorted(rows, key=lambda r: (_REL_RANK.get(r["relevance"], 1), -days.get(r["canonical_url"], 0), r["id"]))


def _dedup_key(url: str) -> str:
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host + (p.path.rstrip("/") or "/")


def spy_niche(conn: sqlite3.Connection, niche_slug: str, cfg: dict[str, Any] | None = None, max_landings: int = 8,
              provider: str = "auto", render: str = "auto", delay_s: float = 2.0, save_html: bool = True) -> dict[str, Any]:
    cfg = cfg or common.load_config()
    summary = _empty_summary(niche_slug)
    warn = provider_warning(provider)
    if warn:
        summary["warnings"].append(warn)
    rows = _select_landings(conn, niche_slug)
    for r in rows:
        summary["destinations"][destination_type(r["canonical_url"])] += 1
    summary["ads_sin_link"] = conn.execute(
        "SELECT COUNT(*) FROM ads WHERE niche_slug=? AND COALESCE(TRIM(link_url),'')=''", (niche_slug,)).fetchone()[0]
    sess = _Session(cfg, provider, render, delay_s, save_html)
    try:
        attempts = 0   # intentos reales de fetch (capturadas + sin cambios + re-extraidas + errores)
        seen: set[str] = set()
        for row in rows:
            if attempts >= max_landings:
                break
            base = {"landing_id": row["id"], "url": row["canonical_url"], "competitor": row["competitor"],
                    "status": "skipped"}
            if row["relevance"] == "irrelevant":
                _tally(summary, {**base, "reason": "irrelevant"})
                continue
            sr = sess.skip_reason(row["canonical_url"])
            if sr:
                _tally(summary, {**base, "reason": sr})
                continue
            key = _dedup_key(row["canonical_url"])
            if key in seen:
                _tally(summary, {**base, "reason": "duplicate_variant"})
                continue
            seen.add(key)
            res = _safe_process(conn, sess, niche_slug, row)
            _tally(summary, res)
            if res["status"] != "skipped":
                attempts += 1
    finally:
        sess.close()
    return summary


def spy_url(conn: sqlite3.Connection, niche_slug: str, url: str, cfg: dict[str, Any] | None = None,
            provider: str = "auto", render: str = "auto", delay_s: float = 2.0, save_html: bool = True) -> dict[str, Any]:
    cfg = cfg or common.load_config()
    summary = _empty_summary(niche_slug)
    warn = provider_warning(provider)
    if warn:
        summary["warnings"].append(warn)
    summary["destinations"][destination_type(url)] += 1
    lid = _ensure_landing(conn, niche_slug, url)
    if lid is None:
        _tally(summary, {"landing_id": None, "url": url, "competitor": None, "status": "skipped", "reason": "scheme"})
        return summary
    row = conn.execute("SELECT l.*, c.page_name AS competitor FROM landings l "
                       "LEFT JOIN competitors c ON c.id=l.competitor_id WHERE l.id=?", (lid,)).fetchone()
    sess = _Session(cfg, provider, render, delay_s, save_html)
    try:
        _tally(summary, _safe_process(conn, sess, niche_slug, row))
    finally:
        sess.close()
    return summary


# ----------------------------------------------------------------------------- reporte

def _price_cell(r: sqlite3.Row) -> str:
    if r["price_amount"] is None:
        return "no visible"
    s = f"{r['price_amount']:g} {r['price_currency'] or ''}".strip()
    return s + (f" / {r['billing']}" if r["billing"] else "")


def write_funnel_report(conn: sqlite3.Connection, niche_slug: str, summary: dict[str, Any] | None = None,
                        reports_dir: str | Path | None = None) -> Path:
    offers = conn.execute(
        """SELECT o.*, l.canonical_url, c.page_name, s.captured_at FROM observed_offers o
           JOIN landings l ON l.id=o.landing_id LEFT JOIN competitors c ON c.id=l.competitor_id
           LEFT JOIN landing_snapshots s ON s.id=o.snapshot_id
           WHERE l.niche_slug=? AND o.id=(SELECT MAX(id) FROM observed_offers WHERE landing_id=o.landing_id)
           ORDER BY c.page_name, l.canonical_url""", (niche_slug,)).fetchall()
    events = conn.execute(
        """SELECT e.*, l.canonical_url, c.page_name FROM change_events e JOIN landings l ON l.id=e.landing_id
           LEFT JOIN competitors c ON c.id=l.competitor_id WHERE l.niche_slug=? ORDER BY e.id DESC LIMIT 100""",
        (niche_slug,)).fetchall()
    summary = summary or _empty_summary(niche_slug)
    kpis = common.kpi_band([
        {"label": "Capturadas", "value": summary["fetched"]},
        {"label": "Sin cambios", "value": summary["unchanged"]},
        {"label": "Re-extraidas", "value": summary.get("reextracted", 0)},
        {"label": "Saltadas", "value": sum(summary["skipped"].values()), "tone": "warn"},
        {"label": "Errores", "value": summary["errors"], "tone": "warn"},
        {"label": "Cambios", "value": summary["changes"], "tone": "accent"},
    ])
    t_offers = common.table(
        ["Competidor", "Landing", "Precio", "Garantia", "Urgencia", "CTA", "Promesa", "Conf."],
        [[o["page_name"] or intel_db.domain_of(o["canonical_url"]), o["canonical_url"], _price_cell(o),
          (f"{o['guarantee_type']} {o['guarantee_days'] or ''}".strip() if o["guarantee_type"] else "no visible"),
          o["urgency"] or "no visible", o["cta"] or "no visible", o["promise"] or "no visible",
          f"{(o['confidence'] or 0):.2f}"] for o in offers], numeric_cols=[7])
    t_changes = common.table(
        ["Fecha", "Competidor", "Landing", "Campo", "Antes", "Ahora"],
        [[e["detected_at"], e["page_name"] or "", e["canonical_url"], e["field"], e["old_value"] or "-",
          e["new_value"] or "-"] for e in events])
    t_skip = common.table(["URL", "Motivo"], [[s["url"], s["reason"]] for s in summary["skipped_items"]]
                          + [[e["url"], f"error: {e['reason']}"] for e in summary["error_items"]])
    html = common.render_page(
        f"Funnel spy: {niche_slug}", "BUILD 08 // FUNNEL SPY",
        "Oferta observada en las landings de los competidores. Cada campo cita texto literal de la pagina; "
        "lo que no aparece figura como no visible.",
        [{"num": "01", "title": "Resumen de la corrida", "html": kpis},
         {"num": "02", "title": "Ofertas observadas por competidor", "html": t_offers},
         {"num": "03", "title": "Cambios detectados", "html": t_changes},
         {"num": "04", "title": "Saltadas y errores", "html": t_skip}],
        nav=[("Índice", "index.html")])
    return common.write_report(f"funnel-{niche_slug}", html, reports_dir)


# ----------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Funnel spy: captura de landings y oferta observada.")
    ap.add_argument("--niche", required=True)
    ap.add_argument("--url", help="URL suelta (crea la fila de landing si falta)")
    ap.add_argument("--max-landings", type=int, default=8)
    ap.add_argument("--provider", default="auto", choices=PROVIDER_CHOICES)
    ap.add_argument("--render", default="auto", choices=["auto", "httpx", "playwright"])
    ap.add_argument("--delay", type=float, default=2.0)
    ap.add_argument("--db")
    ap.add_argument("--no-html", action="store_true", help="no guardar el HTML crudo")
    ap.add_argument("--reports-dir", help="destino del reporte (default reportes/)")
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args(argv)

    cfg = common.load_config()
    conn = intel_db.connect(args.db)
    niche = common.slugify(args.niche)
    warn = provider_warning(args.provider)
    if warn:
        print(f"AVISO: {warn}", file=sys.stderr)
    kw = dict(provider=args.provider, render=args.render, delay_s=args.delay, save_html=not args.no_html)
    if args.url:
        summary = spy_url(conn, niche, args.url, cfg, **kw)
    else:
        summary = spy_niche(conn, niche, cfg, max_landings=args.max_landings, **kw)
    if not args.no_report:
        summary["report"] = str(write_funnel_report(conn, niche, summary, args.reports_dir))
    print(json.dumps({k: v for k, v in summary.items() if k != "items"}, ensure_ascii=False, indent=2))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
