#!/usr/bin/env python3
"""Guia de alta del bucle de infoproductos (M6-P5): revisa sin red lo que falta para cobrar y medir, y escribe
``reportes/alta-cuentas.html`` con los pasos para una persona.

API publica:
    ENV_VARS: tuple                                    variables de entorno que usa el sistema (solo nombres)
    checks(info_cfg, conn) -> list[{"item", "ok", "how"}]
    build_guide(info_cfg, checks_list) -> str          HTML completo
    write_guide(info_cfg, conn=None, reports_dir=None) -> Path

Reglas:
  * Nunca lee ni imprime valores de variables de entorno: solo comprueba que existan y no vacias.
  * Sin red. No guarda ningun secreto en el repositorio: los secretos van en variables de entorno.
  * Lo que no esta confirmado en el plan (seccion 6 de 00-plan-maestro) aparece como "sin confirmar: verificar
    antes de vender", nunca como hecho.

CLI:
    python setup_guide.py [--db RUTA] [--out DIR]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from common import REPO_ROOT, esc, kpi_band, note_box, render_page, table, write_report  # noqa: E402
from info_config import is_leaf, iter_leaves, load_info_config, val  # noqa: E402

SIN_CONFIRMAR = "sin confirmar: verificar antes de vender"
ENV_VARS = ("META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID", "META_PIXEL_ID", "HOTMART_HOTTOK", "GUMROAD_PING_SECRET")
PLATFORM_SECRET = {"hotmart": "HOTMART_HOTTOK", "gumroad": "GUMROAD_PING_SECRET"}
# Codigo ISO de la moneda de cada pais destino (solo codigos; sin cotizaciones).
COUNTRY_CURRENCY = {"MX": "MXN", "CO": "COP", "AR": "ARS", "CL": "CLP", "UY": "UYU", "BR": "BRL", "ES": "EUR"}


# --------------------------------------------------------------------------- comprobaciones (sin red)

def _env_ok(name: str) -> bool:
    return bool((os.environ.get(name) or "").strip())


def _count(conn: sqlite3.Connection | None, sql: str) -> int | None:
    """Cuenta filas; None si no hay base o falta la tabla."""
    if conn is None:
        return None
    try:
        return int(conn.execute(sql).fetchone()[0])
    except sqlite3.OperationalError:
        return None


def _vacio(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _dueno_pendientes(info_cfg: dict) -> list[str]:
    return [path for path, leaf in iter_leaves(info_cfg)
            if leaf.get("confidence") == "dueño" and _vacio(leaf.get("value"))]


def checks(info_cfg: dict, conn: sqlite3.Connection | None) -> list[dict]:
    """Lista de comprobaciones. ``ok`` = listo para usar; ``how`` = qué hacer (sin valores secretos)."""
    out: list[dict] = []

    out.append({
        "item": "Variable META_ACCESS_TOKEN",
        "ok": _env_ok("META_ACCESS_TOKEN"),
        "how": "Token de solo lectura (ads_read) de un usuario del sistema. Ver la sección 05 y la 06.",
    })
    out.append({
        "item": "Variable META_AD_ACCOUNT_ID",
        "ok": _env_ok("META_AD_ACCOUNT_ID"),
        "how": "ID de la cuenta publicitaria, con el formato act_ seguido del número. Ver la sección 05.",
    })
    out.append({
        "item": "Variable META_PIXEL_ID",
        "ok": _env_ok("META_PIXEL_ID"),
        "how": "ID del píxel. Hace falta para CAPI, que hoy queda en modo de prueba (dry run). Ver la sección 05.",
    })
    platform = str(val(info_cfg, "sales.platform", "hotmart") or "hotmart").lower()
    secret = PLATFORM_SECRET.get(platform, "")
    out.append({
        "item": f"Variable {secret or 'de la plataforma'} ({platform})",
        "ok": bool(secret) and _env_ok(secret),
        "how": "Secreto del webhook de la plataforma configurada, copiado de su panel. Ver la sección 04.",
    })

    pendientes = _dueno_pendientes(info_cfg)
    out.append({
        "item": "Valores del dueño completos",
        "ok": not pendientes,
        "how": ("Pendientes en infoproduct.config.json: " + ", ".join(pendientes)) if pendientes
        else "Todos los valores del dueño tienen contenido.",
    })

    monedas = sorted({str(v.get("currency", {}).get("value")).upper()
                      for v in (val(info_cfg, "transfer.target_markets", {}) or {}).values()
                      if isinstance(v, dict) and is_leaf(v.get("currency"))}
                     | set(COUNTRY_CURRENCY.values()))
    faltan = []
    for mon in monedas:
        rate = val(info_cfg, f"fx.rates.{mon}")
        if not isinstance(rate, (int, float)) or rate <= 0:
            faltan.append(mon)
    out.append({
        "item": "Tasas de cambio fx.rates",
        "ok": not faltan,
        "how": ("Cargar a mano, con fecha, las unidades locales por USD de: " + ", ".join(faltan)
                + ". Sin tasa no se convierte ningún importe.") if faltan else "Tasas cargadas para las monedas destino.",
    })

    total = _count(conn, "SELECT COUNT(*) FROM info_offers")
    sin_checkout = _count(conn, "SELECT COUNT(*) FROM info_offers WHERE checkout_url IS NULL OR TRIM(checkout_url) = ''")
    if total is None:
        ok_off, how_off = False, "No hay base intel.db con ofertas todavía. Ver la sección 03."
    elif total == 0:
        ok_off, how_off = False, "Todavía no hay ofertas. Ver la sección 03."
    else:
        ok_off = sin_checkout == 0
        how_off = ("Ofertas sin URL de cobro: %d. Ver la sección 03." % sin_checkout) if sin_checkout else \
            "Todas las ofertas tienen URL de cobro."
    out.append({"item": "Ofertas con URL de cobro", "ok": ok_off, "how": how_off})

    pp_total = _count(conn, "SELECT COUNT(*) FROM platform_products")
    pp_sin = _count(conn, "SELECT COUNT(*) FROM platform_products WHERE offer_id IS NULL")
    ventas_sin = _count(conn, "SELECT COUNT(DISTINCT external_product_id) FROM sales "
                              "WHERE offer_id IS NULL AND external_product_id IS NOT NULL")
    sin_mapear = (pp_sin or 0) + (ventas_sin or 0)
    if pp_total is None:
        ok_pp, how_pp = False, "No hay base intel.db con productos de plataforma. Ver la sección 03."
    elif not pp_total:
        ok_pp, how_pp = False, "Ningún producto de la plataforma está mapeado. Ver la sección 03."
    else:
        ok_pp = sin_mapear == 0
        how_pp = ("Productos de la plataforma sin mapear: %d. Ver la sección 03." % sin_mapear) if sin_mapear else \
            "Todos los productos de la plataforma están mapeados."
    out.append({"item": "Productos de plataforma mapeados", "ok": ok_pp, "how": how_pp})
    return out


# --------------------------------------------------------------------------- HTML

def _sin_confirmar(texto: str) -> str:
    return note_box(texto, tone="warn", label="Sin confirmar:")


def _pct(value: Any) -> str:
    try:
        return f"{float(value) * 100:.1f} %".replace(".", ",")
    except (TypeError, ValueError):
        return "sin dato"


def _usd(value: Any) -> str:
    try:
        return f"{float(value):.2f} USD"
    except (TypeError, ValueError):
        return "sin dato"


def _sec_antes(cfg: dict) -> str:
    filas = [
        ("1", "Hotmart acepta vendedores residentes en Uruguay y qué documento pide", "Plataforma principal", "Dueño (alta real)"),
        ("2", "Gumroad paga a Uruguay (banco en UYU o PayPal)", "Alternativa", "Dueño"),
        ("3", "Payload real de Hotmart (compra, reembolso, contracargo, envío de prueba), nombre de la cabecera del hottok y si trae src, sck o UTM",
         "Mapa de campos de Hotmart", "Dueño captura; el agente ajusta el mapa"),
        ("4", "Ping real de Gumroad y forma de autenticarlo", "Mapa de campos de Gumroad", "Dueño y agente"),
        ("5", "Comisión real de Hotmart (9,9 % más fijo de 0,10, 0,50 o 1,00 USD)", "Punto de equilibrio", "Dueño, con la calculadora"),
        ("6", "Si el píxel nativo de Hotmart deduplica con event_id", "Modo de CAPI", "Agente, con cuenta real"),
        ("7", "Versión de Graph vigente (v27.0) y nombres reales de action_type en Insights", "Auditoría",
         "Agente con token ads_read (un solo GET)"),
        ("8", "Moneda y zona horaria de la cuenta publicitaria", "Auditoría", "Dueño crea la cuenta; el agente la lee"),
        ("9", "Plazos de arrepentimiento para contenido digital en MX, CO y UY, e impuestos de exportación de servicios digitales",
         "Garantía y economía", "Dueño, con abogado o contador"),
        ("10", "Que la Biblioteca de anuncios muestre anuncios comerciales activos de países fuera de la UE, y desde qué cuenta o IP se consulta",
         "Detección y tendencias", "Dueño decide; el agente prueba"),
        ("11", "Dominios de checkout de otras plataformas (Kiwify, Eduzz, Ticto, Hubla, Braip, ClickBank)", "Detección de productos ajenos",
         "Agente, contra capturas reales"),
        ("12", "Topes del dueño: tasa de reembolso máxima, presupuesto por producto y cantidad de creativos muertos para abandonar",
         "Validación", "Dueño"),
        ("13", "Techo de contracargos de Hotmart (0,9 %)", "Auditoría", "Agente, con la página oficial"),
        ("14", "Chromium de Playwright instalado; LibreOffice opcional", "PDF e imágenes", "Agente"),
        ("15", "Endpoint HTTPS público para webhooks (túnel u hosting); mientras no exista se importa CSV",
         "Medición de ventas en vivo", "Dueño"),
    ]
    filas_html = [(n, t, c, q, SIN_CONFIRMAR) for n, t, c, q in filas]
    return (
        "<p>Estos puntos no están confirmados con fuentes oficiales o dependen de la cuenta real del dueño. "
        "Cada uno aparece como <strong>sin confirmar</strong> en los pasos que siguen. Ninguno se da por hecho "
        "hasta verificarlo con la cuenta real.</p>"
        + table(["#", "Hecho sin confirmar", "Condiciona", "Quién", "Estado"], filas_html)
        + _sin_confirmar("Hasta confirmar los puntos 1 a 5 no conviene fijar precios ni abrir tráfico pago.")
    )


def _sec_plataforma(cfg: dict) -> str:
    plataforma = str(val(cfg, "sales.platform", "hotmart"))
    fee_pct = _pct(val(cfg, "platforms.hotmart.fee_pct"))
    fee_fixed = _usd(val(cfg, "platforms.hotmart.fee_fixed_usd"))
    return (
        f"<p>La plataforma configurada hoy es <strong>{esc(plataforma)}</strong>. Hotmart es la principal y "
        "Gumroad la alternativa. Quién hace qué: la persona da de alta las cuentas, mapea los productos y atiende "
        "los reembolsos en la plataforma; el sistema solo los registra.</p>"
        "<ol>"
        "<li>Crear la cuenta de productor en Hotmart. Es gratis. Para persona física pide documento oficial con foto "
        "y validación biométrica. Fuente: centro de ayuda de Hotmart sobre documentos y biometría. "
        + _sin_confirmar("si acepta residentes de Uruguay y qué documento se usa (la cédula sería lo esperable).")
        + "</li>"
        "<li>Cargar la cuenta bancaria de retiro. El retiro mínimo, las monedas y la tarifa de retiro figuran distinto "
        "en las páginas oficiales. " + _sin_confirmar("confirmar en la cuenta real antes de vender.") + "</li>"
        "<li>Consultar con un contador uruguayo el tratamiento de cobros de servicios digitales a compradores del "
        "exterior. " + _sin_confirmar("impuestos de exportación de servicios digitales.") + "</li>"
        f"<li>Confirmar la comisión real con la calculadora de Hotmart antes de fijar precios. El sistema usa hoy "
        f"{fee_pct} más {fee_fixed} (configuración platforms.hotmart). "
        + _sin_confirmar("las páginas oficiales dan fijos distintos de 0,10, 0,50 y 1,00 USD.") + "</li>"
        "<li>Si se usa Gumroad como alternativa, confirmar que paga a Uruguay, en UYU o por PayPal. "
        + _sin_confirmar("pago a Uruguay en Gumroad.") + "</li>"
        "</ol>"
    )


def _sec_producto(cfg: dict) -> str:
    garantia = val(cfg, "offer.guarantee_days_default", 30)
    bump = "activado" if val(cfg, "offer.bump_enabled", True) else "desactivado"
    return (
        f"<p>Con la configuración actual, la oferta usa {esc(garantia)} días de garantía y el bump está {bump}. "
        "Esos valores se cargan igual en la plataforma.</p>"
        "<ol>"
        "<li>Crear el producto en la plataforma con el precio, el bump y la garantía de la oferta aprobada en el "
        "sistema. Hotmart ofrece garantías de 7, 15, 21 o 30 días; Gumroad, 0 o 30. "
        + _sin_confirmar("el plazo legal de arrepentimiento para cada país (offer.legal_withdrawal_days).") + "</li>"
        "<li>Copiar la URL de cobro del producto y guardarla como <code>checkout_url</code> de la oferta en "
        "<code>info_offers</code>. Una oferta sin URL de cobro no pasa el control.</li>"
        "<li>Anotar el ID del producto en la plataforma y mapearlo a la oferta y al rol (principal, bump o upsell) "
        "en <code>platform_products</code>. Un producto sin mapear deja la venta sin oferta y el sistema lo avisa.</li>"
        "</ol>"
    )


def _sec_webhook(cfg: dict) -> str:
    puerto = val(cfg, "sales.webhook.port", 8091)
    host = val(cfg, "sales.webhook.host", "127.0.0.1")
    return (
        "<p>El webhook es la fuente de verdad de los ingresos. El evento de compra hacia Meta es solo una señal de "
        "optimización. Mientras no haya un endpoint HTTPS público, se puede importar CSV exportado de la plataforma.</p>"
        "<h3>Opción A: webhook</h3>"
        "<ol>"
        f"<li>El servidor local escucha en {esc(host)}, puerto {esc(puerto)}. Hace falta un túnel HTTPS o un hosting "
        "que lo exponga; la elección es del dueño. No exponer el puerto sin HTTPS.</li>"
        "<li>En Hotmart, crear el webhook apuntando a la URL pública y copiar el token fijo (hottok) desde la pestaña "
        "de autenticación del webhook. Guardarlo en la variable <code>HOTMART_HOTTOK</code> (sección 06). "
        + _sin_confirmar("nombre de la cabecera del token (X-HOTMART-HOTTOK); la firma no es un HMAC del cuerpo.")
        + "</li>"
        "<li>Enviar la prueba desde el panel de la plataforma y guardar el payload para ajustar el mapa de campos. "
        + _sin_confirmar("esquema real de compra, reembolso y contracargo.") + "</li>"
        "<li>Gumroad: el ping trae el secreto en un parámetro de la URL. Guardarlo en <code>GUMROAD_PING_SECRET</code>. "
        + _sin_confirmar("forma de autenticar el ping de Gumroad.") + "</li>"
        "</ol>"
        "<h3>Opción B: importar CSV</h3>"
        "<ol>"
        "<li>Exportar las ventas desde la plataforma en CSV.</li>"
        "<li>Completar <code>sales.hotmart.csv_columns</code> (o <code>sales.gumroad.csv_columns</code>) con el mapa de "
        "columnas. Sin ese mapa la importación se detiene a propósito con un aviso.</li>"
        "<li>Dejar el archivo en la bandeja de ventas (carpeta <code>sales-inbox</code> o la carpeta de datos del "
        "proyecto). Lo procesado pasa a <code>procesados</code>; lo inválido, a <code>errores</code>.</li>"
        "</ol>"
        + note_box("Los datos personales de compradores no se guardan: el email se reemplaza por un hash y el crudo "
                   "se redacta. Aun así, no subir exportaciones reales al repositorio.", tone="teal", label="Privacidad:")
    )


def _sec_meta(cfg: dict) -> str:
    return (
        "<ol>"
        "<li>Confirmar la cuenta publicitaria, con su moneda y zona horaria. El dueño la crea y el sistema la lee. "
        + _sin_confirmar("moneda y zona horaria de la cuenta real (plan, punto 8).") + "</li>"
        "<li>En Business Settings de Meta, crear un usuario del sistema. Su token puede vencer \"nunca\" o a los 60 días; "
        "elegir según la rotación que se quiera.</li>"
        "<li>Asignar al usuario solo la cuenta publicitaria y generar el token con el permiso <code>ads_read</code>. "
        "No agregar permisos de escritura: un token con escritura filtrado puede modificar campañas. Para leer una "
        "cuenta propia alcanza el acceso estándar; para una cuenta ajena hace falta acceso avanzado. "
        + _sin_confirmar("si ads_read bloquea las herramientas de escritura de otros conectores.") + "</li>"
        "<li>Crear el píxel en la cuenta y anotar su ID (<code>META_PIXEL_ID</code>). La CAPI queda en modo de "
        "prueba (dry run) por configuración. "
        + _sin_confirmar("si el píxel nativo de Hotmart deduplica con el event_id.") + "</li>"
        "<li>Dominio: verificar el dominio de la página de venta en Meta. "
        + _sin_confirmar("los pasos de pantalla no están documentados en el repositorio.") + "</li>"
        "<li>Lectura de prueba: un único GET de lectura con el token confirma la versión de Graph y los nombres de "
        "las acciones. La versión por defecto es v27.0 (variable opcional <code>META_GRAPH_API_VERSION</code>). "
        + _sin_confirmar("versión vigente y nombres de action_type, hasta hacer ese GET.") + "</li>"
        "</ol>"
        + note_box("Las cifras de Meta no son las de la plataforma de cobro: Meta suele informar menos compras. "
                   "Conciliar contra las ventas del libro, no contra el píxel.", tone="teal", label="Medición:")
        + note_box("Consultar la Biblioteca de anuncios desde una cuenta que no sea la de la pauta. "
                   "Es una zona gris de los términos de Meta.", tone="warn", label="Riesgo:")
    )


def _sec_env() -> str:
    filas = [
        ("META_ACCESS_TOKEN", "Lectura de métricas con ads_read", "Usuario del sistema (sección 05)"),
        ("META_AD_ACCOUNT_ID", "Cuenta publicitaria, con formato act_ seguido del número", "Business Settings (sección 05)"),
        ("META_PIXEL_ID", "Evento Purchase por CAPI (hoy en modo de prueba)", "Píxel de la cuenta (sección 05)"),
        ("META_GRAPH_API_VERSION", "Opcional. Por defecto v27.0", "Sin confirmar hasta el GET de prueba"),
        ("HOTMART_HOTTOK", "Verificar los webhooks de Hotmart", "Webhook de Hotmart (sección 04)"),
        ("GUMROAD_PING_SECRET", "Verificar los pings de Gumroad", "Ping de Gumroad (sección 04)"),
    ]
    return (
        "<p>Los secretos van en variables de entorno y nunca en un archivo del repositorio ni en la configuración "
        "JSON. Esta guía no muestra valores.</p>"
        + table(["Variable", "Para qué", "Dónde se obtiene"], filas)
        + "<p>Definirla en la sesión de PowerShell antes de correr el sistema:</p>"
        "<pre><code>$env:META_ACCESS_TOKEN = '&lt;pegar aquí, sin guardarlo en un archivo&gt;'</code></pre>"
        + note_box("El historial de PowerShell puede guardar esa línea. Después de usarla, borrarla del historial, o "
                   "definir la variable en las variables de usuario de Windows.", tone="warn", label="Cuidado:")
    )


def _sec_estado(checks_list: list[dict]) -> str:
    listos = sum(1 for c in checks_list if c.get("ok"))
    filas = [(c["item"], "Listo" if c.get("ok") else "Pendiente", c.get("how", "")) for c in checks_list]
    return (
        kpi_band([{"label": "Comprobaciones listas", "value": f"{listos}/{len(checks_list)}",
                   "tone": "teal" if listos == len(checks_list) else "warn"}])
        + note_box("Calculado al generar esta guía. Indica solo si existe o está completo; no muestra valores.")
        + table(["Ítem", "Estado", "Qué hacer"], filas)
    )


def build_guide(info_cfg: dict, checks_list: list[dict]) -> str:
    """HTML completo de la guía (siete secciones numeradas)."""
    sections = [
        {"num": "01", "title": "Antes de vender: lo que no está confirmado", "html": _sec_antes(info_cfg)},
        {"num": "02", "title": "Cuenta en la plataforma de cobro", "html": _sec_plataforma(info_cfg)},
        {"num": "03", "title": "Producto y URL de cobro", "html": _sec_producto(info_cfg)},
        {"num": "04", "title": "Webhook o importación por CSV", "html": _sec_webhook(info_cfg)},
        {"num": "05", "title": "Cuenta publicitaria y token de solo lectura", "html": _sec_meta(info_cfg)},
        {"num": "06", "title": "Variables de entorno", "html": _sec_env()},
        {"num": "07", "title": "Estado actual", "html": _sec_estado(checks_list)},
    ]
    return render_page(
        title="Guía de alta: cobro, medición y cuentas",
        kicker="Alta de cuentas",
        dek="Lo que hay que dejar listo, en orden, para cobrar desde la plataforma y medir con la cuenta publicitaria. "
            "Ningún secreto va en este archivo ni en el repositorio.",
        sections=sections,
        nav=[("Índice", "index.html")],
    )


def write_guide(info_cfg: dict, conn: sqlite3.Connection | None = None, reports_dir: str | Path | None = None) -> Path:
    """Genera ``reportes/alta-cuentas.html`` (o ``reports_dir/alta-cuentas.html``) y devuelve su ruta."""
    html = build_guide(info_cfg, checks(info_cfg, conn))
    return write_report("alta-cuentas", html, reports_dir)


# --------------------------------------------------------------------------- CLI

def _open_readonly(db_path: str | None) -> sqlite3.Connection | None:
    path = Path(db_path) if db_path else Path(os.getenv("INTEL_DB") or REPO_ROOT / "intel.db")
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Genera la guía de alta (alta-cuentas.html). No muestra secretos.")
    ap.add_argument("--db", default=None, help="Base SQLite (por defecto INTEL_DB o intel.db del repo).")
    ap.add_argument("--out", default=None, help="Directorio de salida (por defecto reportes/).")
    args = ap.parse_args(argv)
    cfg = load_info_config()
    conn = _open_readonly(args.db)
    try:
        lista = checks(cfg, conn)
        path = write_guide(cfg, conn, args.out)
    finally:
        if conn is not None:
            conn.close()
    print(f"Guia escrita en {path}")
    print(f"Comprobaciones listas: {sum(1 for c in lista if c['ok'])}/{len(lista)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
