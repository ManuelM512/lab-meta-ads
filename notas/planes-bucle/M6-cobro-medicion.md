# M6 — Cobro, entrega y medición

**Objetivo.** Registrar en `intel.db` cada venta, bump, reembolso y contracargo que llegue de la plataforma (Hotmart principal, Gumroad alternativa), detrás de un adaptador intercambiable. El webhook es la fuente de verdad de los ingresos. El evento de compra hacia Meta es solo una señal de optimización.

**v1.**
- P1: libro de ventas, simulador y bandeja.
- P2: Hotmart.
- P3: Gumroad.
- P4: servidor de webhook y CAPI.
- P5: guía de alta.

**No incluye.** Checkout propio, entrega (la hace la plataforma), emails, recuperación de carrito.

## Configuración (secciones `platforms` y `sales`)

**`platforms`:**
- `hotmart.fee_pct` 0.099 y `fee_fixed_usd` 0.50 (A, las páginas se contradicen: verificar).
- `hotmart.chargeback_ceiling` 0.009 (A, por resumen).
- `hotmart.fee_refunded_on_refund` null (sin dato).
- `gumroad.fee_pct` 0.10, `fee_fixed_usd` 0.50 y `discover_fee_pct` 0.30 (A).
- `gumroad.paypal_extra_pct` 0.02 (C).
- `gumroad.fee_refunded_on_refund` false (A).

**`sales`:**
- `platform` `"hotmart"` (dueño).
- `pii_keys`: email, name, first_name, last_name, phone, document, doc, cpf, address, ip (opinion).
- `hotmart`:
  - `token_header` `"X-HOTMART-HOTTOK"` (C, verificar).
  - `tracking_param` `"sck"` (C).
  - `csv_columns` `{}` (dueño).
  - `field_map`, rutas con punto (C, verificar):

    | Campo | Ruta |
    |---|---|
    | event | `event` |
    | event_id | `id` |
    | transaction | `data.purchase.transaction` |
    | product_id | `data.product.id` |
    | amount | `data.purchase.price.value` |
    | currency | `data.purchase.price.currency_value` |
    | email | `data.buyer.email` |
    | occurred_at | `data.purchase.approved_date` (ms) |
    | tracking | `data.purchase.origin.sck` |

  - `event_map` (C, terceros):

    | Evento de Hotmart | Tipo normalizado |
    |---|---|
    | PURCHASE_APPROVED | compra_aprobada |
    | PURCHASE_REFUNDED | reembolso |
    | PURCHASE_CHARGEBACK | contracargo |
    | PURCHASE_CANCELED | cancelada |
    | PURCHASE_BILLET_PRINTED | pendiente |
    | PURCHASE_DELAYED | pendiente |

- `gumroad`:
  - `auth` `"query_secret"` (opinion, verificar).
  - `field_map` (C): `sale_id`, `product_id`, `price` (centavos), `currency`, `email`, `refunded`, `disputed`, `sale_timestamp`, `url_params[utm_content]`.
  - `csv_columns` `{}`.
- `capi`:
  - `mode` `"platform_native"` (opinion: evita el doble conteo hasta confirmar la deduplicación).
  - `dry_run` true.
- `webhook`: `host` `"127.0.0.1"`, `port` 8091, `max_body_bytes` 1000000.

## M6-P1 — Libro de ventas, simulador y bandeja (`sales_core.py`, `sales_sim.py`)

Evento normalizado: `{"platform","event_id","transaction_id","type","external_product_id","amount","currency","fee"|None,"buyer_email"|None,"occurred_at","utm_content","raw"}`.

```python
redact(raw: Any, info_cfg) -> Any                 # quita pii_keys de forma recursiva
ingest_events(conn, events, info_cfg, source: str, signature_ok: bool, simulated=False) -> {"new","duplicates","ignored","orphans","errors"}
summary(conn, info_cfg, offer_id=None, niche_slug=None, since=None, until=None) -> dict   # por moneda
load_adapter(platform: str) -> module            # perezoso: {"hotmart":"sales_hotmart","gumroad":"sales_gumroad"}
ingest_inbox(conn, inbox_dir: Path, info_cfg) -> dict
run_stage(ctx) -> dict                            # bandeja: --sales-inbox o data_dir/sales-inbox
```

**Reglas del libro (`sales`, una fila por transacción y rol):**
- **Rol y oferta.** Salen de `platform_products`. Si el producto no está mapeado: rol `principal`, `offer_id` NULL y aviso.
- **`compra_aprobada`.** Upsert con estado `aprobada`. La comisión es la del adaptador o, si no viene, `info_economics.platform_fee`. Una compra que llega después de un reembolso de la misma fila no la reabre.
- **`reembolso`.** Pasa a `reembolsada` y guarda `refunded_at`. No crea fila. La comisión se conserva según `fee_refunded_on_refund`. Si todavía no existe la compra, el evento queda como huérfano y se reaplica al final de la ingesta.
- **`contracargo`.** Pasa a `contracargo`.
- **`cancelada`.** Si la venta estaba aprobada, pasa a `cancelada`. Si no, se ignora.
- **`pendiente`.** Solo se guarda en `sales_events`, nunca en `sales` (Pix y boleto se cuentan recién cuando se aprueban).
- **Deduplicación.** El duplicado de `(platform, event_id)` cuenta en `duplicates`.
- **Comprador.** `buyer_hash = sha256(email.strip().lower())`. El email nunca se guarda.
- **Crudo.** `raw_redacted_json = redact(raw)`.

**`summary`** devuelve: `orders`, `gross`, `fees`, `refunds`, `chargebacks`, `net`, `aov`, `bump_take_rate`, `refund_rate`, `chargeback_rate`, `provisional_orders` (dentro de la garantía de la oferta), `unmapped`.

**Bandeja.**
- `*.json` con forma `{"platform","headers","body"}`: el adaptador hace `verify` y `parse`.
- `*.csv` con nombre `<plataforma>-*.csv`: `parse_csv`.
- `*.events.json`: eventos ya normalizados del simulador, `source='sim'`.
- Lo procesado se mueve a `procesados/`. Lo inválido va a `errores/` con un `.err.txt`.

**`sales_sim.generate(offer_id, n_orders, bump_rate, refunds, chargebacks, duplicates, platform, currency, price, bump_price, asset_codes, seed, start)`:**
- Devuelve eventos normalizados deterministas (`random.Random(seed)`).
- Emails sintéticos `@example.com`.
- `write_inbox(events, inbox_dir)`.

**`test_sales_core.py`:**
- 20 pedidos con un bump del 30 %, 2 reembolsos, 1 contracargo y 3 duplicados dan 26 filas: 20 principales más 6 bumps.
- 3 duplicados.
- El reembolso no crea fila.
- `net` coincide con el cálculo manual.
- Un reembolso que llega antes que su compra se resuelve en la misma corrida.
- `pendiente` no aparece en `sales`.
- No hay emails en la base: buscar `@` en `raw_redacted_json` da 0.
- La etapa sin bandeja queda `skipped`.

## M6-P2 — Adaptador Hotmart (`sales_hotmart.py`)

```python
verify(headers: dict, raw: bytes, secret: str) -> bool     # hmac.compare_digest; secret vacío -> False siempre
parse(raw: bytes, headers: dict, info_cfg) -> list[dict]
parse_csv(path, info_cfg) -> list[dict]                    # sin csv_columns -> ValueError("configurar sales.hotmart.csv_columns")
sample_payload(event: dict, info_cfg) -> dict              # payload sintético con "_synthetic": true, usado por tests y simulador
```
- Las rutas y los eventos salen de `field_map` y `event_map`.
- Un evento desconocido se ignora y se registra.
- Si falta un campo obligatorio, se agrega a `errors` sin excepción.
- `approved_date` en milisegundos se convierte a ISO UTC.
- `tracking` va a `utm_content`.

Tests:
- `parse(sample_payload(ev)) == ev`, salvo `raw`.
- Token incorrecto da False.
- Secreto vacío da False.
- Un evento desconocido se ignora.
- Si falta la transacción, el error queda registrado.

## M6-P3 — Adaptador Gumroad (`sales_gumroad.py`)

Misma interfaz que el de Hotmart.
- El cuerpo llega `x-www-form-urlencoded`.
- `verify` compara el parámetro de query `k` del webhook con el secreto.
- El tipo se deduce así: `disputed=true` es contracargo; `refunded=true` es reembolso; si no, compra aprobada.
- `event_id = f"{sale_id}:{tipo}"`.
- `price` viene en centavos y se divide por 100.

Tests: los mismos casos que Hotmart, más los centavos y el reembolso derivado del flag.

## M6-P4 — Servidor de webhook y CAPI (`sales_webhook.py`, `capi_purchase.py`)

**`sales_webhook.serve(db, info_cfg, host=None, port=None)`.** Usa `ThreadingHTTPServer`.
- `POST /webhook/<platform>`.
- El secreto sale del entorno: `HOTMART_HOTTOK` o `GUMROAD_PING_SECRET`.
- Respuestas: cuerpo mayor a `max_body_bytes` → 413; firma inválida → 401 (se registra igual con `signature_ok=0`, sin aplicarla al libro); JSON mal formado → 400.
- Todo el handler va dentro de un `try` que responde 500 sin tumbar el proceso.
- Responde 200 en menos de 5 segundos.

**`capi_purchase`:**
```python
build_event(conn, platform, transaction_id, info_cfg, consent: bool) -> dict | None
send(events, info_cfg, pixel_id, token, transport=None) -> dict
```
- Evento: `event_name="Purchase"`, `event_id=f"{platform}:{tx}"`, `action_source="website"`, `user_data.em=[buyer_hash]`, `custom_data={"value": principal+bump, "currency"}`.
- Sin consentimiento devuelve None.
- `send` hace POST a `https://graph.facebook.com/<audit.graph_api_version>/<pixel_id>/events` con httpx solo si `mode=="server"` y `dry_run` es false. En cualquier otro caso devuelve el payload sin red.

Tests con un servidor real en `127.0.0.1:0`:
- Válido → 200 y una fila.
- Token malo → 401.
- Cuerpo mal formado → 400, y la petición siguiente responde.
- Duplicado → 200 sin filas nuevas.

Tests de CAPI con `httpx.MockTransport`:
- Con dry run no se manda nada.
- En modo servidor sale 1 POST con su `event_id`.
- Sin consentimiento → None.

## M6-P5 [Haiku] — Guía de alta (`setup_guide.py`)

`checks(info_cfg, conn) -> list[{"item","ok","how"}]` revisa sin red:
- que existan las variables de entorno `META_ACCESS_TOKEN`, `META_AD_ACCOUNT_ID`, `META_PIXEL_ID`, `HOTMART_HOTTOK` o `GUMROAD_PING_SECRET` (nunca imprime los valores);
- valores `dueño` que siguen en su default;
- `fx.rates` de las monedas destino;
- ofertas sin checkout;
- productos de plataforma sin mapear.

Escribe `reportes/alta-cuentas.html` con los pasos: alta en Hotmart (documento y biometría), usuario del sistema con permiso solo `ads_read`, píxel, dominio, túnel HTTPS (o importar CSV). Test: sin variables, todo da `ok=false`, y el HTML no contiene el valor del token de prueba.

## Dependencias

- P1 depende de M0 y M5-P1 (para `platform_products`).
- P2 a P5 van en paralelo, en la Tanda 2.
- M7, M8 y M9 leen `sales` y `summary`.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_sales_core.py; python test_sales_hotmart.py; python test_sales_gumroad.py; python test_sales_webhook.py; python test_capi_purchase.py; python test_setup_guide.py
```

El orquestador comprueba:
- `SELECT status, COUNT(*) FROM sales GROUP BY status`.
- Que no haya emails en la base.

## Persona

- Da de alta las cuentas.
- Mapea los productos de la plataforma.
- Captura los payloads reales (verificación previa, ítems 3 y 4).
- Atiende los reembolsos en la plataforma; el sistema solo los registra.
