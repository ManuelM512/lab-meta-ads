#!/usr/bin/env python3
"""Tests de setup_guide (M6-P5). Script plano con assert; sin red; base y guia en .tmp_test_setup_guide/."""
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import setup_guide as sg  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_setup_guide"
FAKE_TOKEN = "EAAFAKETOKEN" + "x9Q" * 12          # valor de prueba, nunca real
FAKE_PIXEL = "1234567890123456"
SECRET_PATTERNS = [
    re.compile(r"EAA[A-Za-z0-9]{16,}"),            # forma de token de Meta
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),           # hex largo
    re.compile(r"[A-Za-z0-9_\-]{40,}"),            # cadena larga tipo token
    re.compile(r"sk_(live|test)_[A-Za-z0-9]+"),
]
ENV_KEYS = list(sg.ENV_VARS)


def _clear_env():
    saved = {k: __import__("os").environ.get(k) for k in ENV_KEYS}
    for k in ENV_KEYS:
        __import__("os").environ.pop(k, None)
    return saved


def _restore_env(saved):
    import os
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _sin_secretos(html: str):
    hallazgos = []
    for pat in SECRET_PATTERNS:
        for m in pat.finditer(html):
            hallazgos.append(m.group(0))
    return hallazgos


def _sin_emojis(html: str):
    for ch in html:
        cp = ord(ch)
        assert not (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF), f"emoji en la guia: U+{cp:04X}"


def main():
    import os
    import intel_db

    cfg = load_info_config()
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    saved = _clear_env()
    conn = None
    try:
        db = TMP / "t.db"
        conn = intel_db.connect(db)

        # 1. Sin variables ni datos: todo da ok=false.
        lista = sg.checks(cfg, conn)
        assert lista and all({"item", "ok", "how"} <= set(c) for c in lista), lista
        malos = [c["item"] for c in lista if c["ok"]]
        assert not malos, f"sin variables no deberia haber nada listo: {malos}"

        # 2. Un valor de prueba en el entorno: el item pasa a ok, el valor no aparece en la guia.
        os.environ["META_ACCESS_TOKEN"] = FAKE_TOKEN
        os.environ["META_AD_ACCOUNT_ID"] = "act_000000000000001"
        os.environ["META_PIXEL_ID"] = FAKE_PIXEL
        plataforma = str(sg.val(cfg, "sales.platform", "hotmart")).lower()
        os.environ[sg.PLATFORM_SECRET.get(plataforma, "HOTMART_HOTTOK")] = "SECRETO_DE_PRUEBA_NO_REAL"
        lista = sg.checks(cfg, conn)
        por_item = {c["item"]: c for c in lista}
        assert por_item["Variable META_ACCESS_TOKEN"]["ok"] is True
        assert por_item["Variable META_AD_ACCOUNT_ID"]["ok"] is True

        # 3. Ofertas y productos: sin oferta no hay nada listo; con oferta sin URL sigue pendiente.
        conn.execute("INSERT INTO info_offers(niche_slug, platform, currency, price, checkout_url) "
                     "VALUES ('nicho-prueba', 'hotmart', 'MXN', 297, NULL)")
        conn.execute("INSERT INTO platform_products(platform, external_product_id, offer_id, role) "
                     "VALUES ('hotmart', 'PROD-PRUEBA-1', NULL, 'principal')")
        conn.commit()
        lista = sg.checks(cfg, conn)
        por_item = {c["item"]: c for c in lista}
        assert por_item["Ofertas con URL de cobro"]["ok"] is False
        assert por_item["Productos de plataforma mapeados"]["ok"] is False
        assert "sin mapear" in por_item["Productos de plataforma mapeados"]["how"]

        # 4. Una oferta con URL y un producto mapeado: ok.
        conn.execute("UPDATE info_offers SET checkout_url = 'https://pago.example/prueba' WHERE id = 1")
        conn.execute("UPDATE platform_products SET offer_id = 1 WHERE external_product_id = 'PROD-PRUEBA-1'")
        conn.commit()
        lista = sg.checks(cfg, conn)
        por_item = {c["item"]: c for c in lista}
        assert por_item["Ofertas con URL de cobro"]["ok"] is True
        assert por_item["Productos de plataforma mapeados"]["ok"] is True

        # 5. Guia: se escribe, tiene las siete secciones, sin emojis, sin valores de secreto.
        out = sg.write_guide(cfg, conn, reports_dir=TMP)
        assert out == TMP / "alta-cuentas.html", out
        html = out.read_text(encoding="utf-8")
        for n in range(1, 8):
            assert f'<span class="sec-num">0{n}</span>' in html, f"falta la seccion 0{n}"
        assert "Guía de alta" in html and "Estado actual" in html
        assert html.count("sin confirmar: verificar antes de vender") >= 15, "faltan marcas de sin confirmar"
        assert FAKE_TOKEN not in html, "el token de prueba aparece en la guia"
        assert FAKE_PIXEL not in html and "SECRETO_DE_PRUEBA_NO_REAL" not in html
        hallazgos = _sin_secretos(html)
        assert not hallazgos, f"posibles secretos en la guia: {hallazgos[:5]}"
        _sin_emojis(html)
        assert 'lang="es"' in html
        assert "$env:META_ACCESS_TOKEN" in html  # el paso usa variable de entorno, no archivo

        # 6. Sin base (conn None): la guia se genera igual y los items de datos quedan pendientes.
        out2 = sg.write_guide(cfg, None, reports_dir=TMP / "sin_base")
        html2 = out2.read_text(encoding="utf-8")
        assert "Estado actual" in html2 and not _sin_secretos(html2)
        lista_sin_base = sg.checks(cfg, None)
        assert all(not c["ok"] for c in lista_sin_base if c["item"].startswith(("Ofertas", "Productos"))), lista_sin_base
    finally:
        if conn is not None:
            conn.close()
        _restore_env(saved)
        shutil.rmtree(TMP, ignore_errors=True)
    print("OK test_setup_guide")


if __name__ == "__main__":
    main()
