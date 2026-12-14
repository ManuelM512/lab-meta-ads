# M8 — Auditar campañas (solo lectura)

**Objetivo.** Leer de Meta (o de un JSON con forma de Graph) las cuentas, anuncios y métricas diarias. Cruzarlas con las ventas reales de M6 y emitir **recomendaciones** con regla, motivo y cifras. Una persona decide en M9.

**v1.** P1 carga desde fixture, reglas centrales y reporte; P2 cliente Graph en vivo (solo GET) y `judge --live` delega en él; P3 reglas completas y conciliación.

**No incluye.** Escribir en Meta (crear, editar, pausar, escalar), reglas automáticas ni permiso `ads_management`.

## Configuración (sección `audit`)

| Clave | Valor | Fuente |
|---|---|---|
| `graph_api_version` | "v27.0" | B; verificar (ítem 7) |
| `attribution_windows` | ["7d_click","1d_view"] | A; 7d_view y 28d_view ya no existen |
| `action_types` | `{"link_click":["link_click"],"landing_page_view":["landing_page_view","omni_landing_page_view"],"initiate_checkout":["offsite_conversion.fb_pixel_initiate_checkout","initiate_checkout","omni_initiated_checkout"],"purchase":["offsite_conversion.fb_pixel_purchase","purchase","omni_purchase"]}` | C; verificar |
| `lookback_days` | 14 | opinion |
| `exclude_today` | true | opinion: el día en curso es parcial |
| `cpa_over_target_day` | 10 | B |
| `fatigue_frequency` | 3 | B |
| `fatigue_ctr_drop` | 0.30 | B |
| `ctr_link_min_pct` | 1.0 | B (1,0–1,2) |
| `min_impressions_ctr` | 2000 | opinion |
| `lpv_rate_min` | 0.70 | B |
| `ic_rate_min` | 0.05 | C |
| `meta_vs_real_alert` | 1.40 | C |
| `scale_min_days` | 3 | B (3–5) |
| `scale_max_frequency` | 2 | B |
| `scale_step_pct` | [20,30] | B |
| `scale_min_purchases` | 10 | B |
| `checkout_rate_min` | 0.2 | opinion |
| `chargeback_warn` | 0.005 | B |
| `page_limit` | 500 | opinion |
| `max_retries` | 5 | opinion |
| `backoff_base_s` | 2 | opinion |

Múltiplos de gasto: de `validate.*`. Techo de contracargos: `platforms.<p>.chargeback_ceiling`.

## M8-P1 — Carga, reglas centrales y reporte (`ad_audit.py`)

```python
parse_asset_code(name: str) -> str | None            # r"\[(A\d+)\]" -> "A17"
normalize_row(row: dict, info_cfg) -> dict           # fila de insights de Graph -> columnas de ad_daily_metrics
load_insights(conn, paths: list[Path], info_cfg, source="fixture") -> {"accounts","ads","rows"}
ad_summary(conn, ad_id, info_cfg, until: str) -> dict
evaluate_rules(conn, run_date: str, info_cfg) -> list[dict]
write_audit_report(conn, run_date, reports_dir) -> Path
run_stage(ctx) -> dict
```

**Carga.**
- Las rutas incluyen `account.json` (`id`, `name`, `currency`, `timezone_name`, `account_status`, `disable_reason`) e insights paginados.
- `paging.next` en un fixture es un nombre de archivo relativo y se sigue.
- `normalize_row`:
  - `link_clicks` = `inline_link_clicks` (si falta, la acción `link_click`).
  - Para cada clave de `action_types` toma el **primer** `action_type` presente, sin sumar alias, para no contar dos veces.
  - `purchase_value` sale de `action_values` con la misma regla.
  - `date` = `date_start`, que viene en la zona horaria de la cuenta.
  - `attribution_json` = ventanas pedidas.
- Upsert en `ad_daily_metrics` por PK. `ad_entities` toma nombre, estado y `asset_code`. `ad_accounts` toma el resto.
- Las filas con `date == hoy` (en la zona de la cuenta) se descartan si `exclude_today`.

**`ad_summary`** devuelve:
- totales y `days` (días con gasto);
- `ctr_link_pct`, `lpv_rate` e `ic_rate`;
- `meta_purchases`;
- `real_purchases`: `sales` con `utm_content = asset_code`, rol `principal`, estado `aprobada`, en el rango;
- `target_cpa`: la oferta del asset, pasada por `info_economics.unit_economics` y convertida a la moneda de la cuenta con `fx.rates`. Si no hay tasa: `None` y `notes += "sin tasa"`.

**Reglas centrales.** Cada una devuelve `{"ad_id","level","action","rule_id","reason","metrics"}`:

| Id | Condición | Acción |
|---|---|---|
| R0 | `account_status != 1` | `alerta` (cuenta), motivo con `disable_reason` |
| R2 | gasto en un anuncio cuyo `asset_code` pertenece a un experimento sin `aprobar_plan_test` vigente | `alerta` "gasto sin plan aprobado" |
| R3 | gasto ≥ `look_spend_multiple` × objetivo y 0 ventas reales | `mirar` |
| R4 | gasto ≥ `kill_spend_multiple` × objetivo y 0 ventas reales | `apagar` (reemplaza a R3) |
| R10 | `meta_purchases / max(real,1) > meta_vs_real_alert` con meta ≥ 3 | `revisar_seguimiento`; suprime R4 de ese anuncio |

- Sin objetivo (falta la tasa), R3 y R4 no se evalúan y el motivo lo dice.
- Las recomendaciones se insertan en `ad_recommendations` (`status='pendiente'`). La clave única evita duplicados en una segunda corrida del mismo día.

**`run_stage`.**
1. Si `--live-meta`, llama a `_try("meta_insights", "fetch_to_db")(conn, info_cfg)`. Si no, usa `--insights-json`. Si no hay ninguno, `skipped`.
2. Evalúa las reglas.
3. Pone en `EN_CURSO` los experimentos con plan aprobado y gasto en sus assets.
4. Llama a `info_scorecard.evaluate_info` (import perezoso) por cada experimento `EN_CURSO`.
5. Escribe el reporte.
6. Devuelve `ok` con "N recomendaciones (K apagar)".

**Reporte** `reportes/auditoria-<fecha>.html`: 01 cuenta (moneda, zona, estado); 02 recomendaciones por acción; 03 por anuncio: gasto, CTR, LPV, IC, compras Meta/reales, CPA real; 04 pie "Esta máquina no modifica campañas: aplicar a mano en Ads Manager".

**`test_ad_audit.py`.** Usa los fixtures de M10-P0, la base temporal y ventas del simulador solo para `[A2]`.
- 2 páginas dan 28 filas; una segunda carga deja 28.
- `parse_asset_code("Kit [A3] v2") == "A3"`.
- Un anuncio sin ventas y con gasto ≥ 3× da `apagar`; con 1,5× da `mirar`.
- `[A2]` con ventas no recibe `apagar`.
- Con cuenta en estado 2: R0.
- Un experimento sin plan aprobado y con gasto: R2.
- Meta 6 contra real 1: R10, sin R4.
- Moneda MXN sin tasa: R3 y R4 no evaluadas, nota "sin tasa".
- Solo lectura: el código fuente de `ad_audit.py` no contiene `.post(`, `"POST"` ni `requests`.

## M8-P2 — Cliente Graph en vivo (`meta_insights.py`; edita `judge.py`)

```python
class GraphError(Exception): code, subcode, message
get(path, params, token, info_cfg, transport=None) -> dict      # solo GET, con backoff
fetch_account(account_id, token, info_cfg, transport=None) -> dict
fetch_ads(account_id, token, info_cfg, transport=None) -> list[dict]   # id, name, effective_status, adset_id, campaign_id, ad_review_feedback
fetch_insights(account_id, token, since, until, info_cfg, transport=None) -> list[dict]
fetch_to_db(conn, info_cfg, transport=None, since=None, until=None) -> dict
```

**Petición.**
- Base: `https://graph.facebook.com/<graph_api_version>/`.
- Insights: `level=ad`, `time_increment=1`, `action_attribution_windows` de la configuración y `limit=page_limit`.
- Campos: `ad_id`, `ad_name`, `adset_id`, `campaign_id`, `spend`, `impressions`, `reach`, `frequency`, `inline_link_clicks`, `actions`, `action_values`, `video_thruplay_watched_actions`.
- Paginación con `paging.next` hasta agotar.

**Credenciales.** `META_ACCESS_TOKEN` y `META_AD_ACCOUNT_ID` solo del entorno; los errores redactan `access_token=`.

**Errores.**
- Códigos 4, 17, 32, 613 o HTTP 429: backoff `backoff_base_s × 2^n` hasta `max_retries` (con `sleep` inyectable en tests).
- 190 → `GraphError` "token vencido o inválido".
- 200/10 → "falta permiso ads_read".

**Rango:** últimos `lookback_days`, zona de la cuenta.

**Juez.** `judge.py --live` reemplaza `fetch_meta_insights` por una llamada a `meta_insights.fetch_insights` (import con `sys.path` hacia `opportunity-machine/scripts`) y adapta el resultado al formato actual de `ad`. Toma la versión de la configuración.

**`test_meta_insights.py`** con `httpx.MockTransport`:
- Dos páginas se unen.
- **Todas** las peticiones registradas son GET.
- La URL contiene `v27.0`, `time_increment=1` y `7d_click`.
- Dos 429 seguidos de 200 hacen 3 llamadas.
- 190 lanza `GraphError` y el mensaje no contiene el token.
- `fetch_to_db` deja filas con `source='graph'`.
- `test_judge.py` sigue pasando.

## M8-P3 — Reglas completas y conciliación (edita `ad_audit.py`)

| Id | Condición | Acción |
|---|---|---|
| R1 | `effective_status` en DISAPPROVED / WITH_ISSUES, o `review_feedback` no vacío | `alerta` |
| R5 | día ≥ `cpa_over_target_day` y CPA real > objetivo × (1 + `validate.cpa_over_target_kill`) | `apagar` |
| R6 | frecuencia > `fatigue_frequency` y CTR de los últimos 3 días ≤ (1 − `fatigue_ctr_drop`) × CTR de los primeros 3 | `renovar_creativo` |
| R7 | impresiones ≥ `min_impressions_ctr` y CTR < `ctr_link_min_pct` | `iterar_creativo` |
| R8 | LPV / clics < `lpv_rate_min` (con ≥ 100 clics) | `revisar_pagina` |
| R9 | IC / LPV < `ic_rate_min` | `iterar_oferta`; si IC sano y compras reales / IC < `checkout_rate_min`: `revisar_checkout` |
| R11 | ≥ `scale_min_days` días con CPA real ≤ objetivo, frecuencia < `scale_max_frequency`, compras reales ≥ `scale_min_purchases` y ≥ 7 días | `candidato_escalar` con el texto "subir +20–30 % a mano". Si hay menos de 50 compras por semana, agrega "aprendizaje limitado" |

**`reconcile(conn, since, until, info_cfg) -> dict`:**
- compras Meta contra reales por día y por `asset_code`;
- ventas sin `utm_content` o con un código desconocido (`huerfanas`);
- anuncios sin `asset_code`;
- tasa de contracargos contra `chargeback_warn` y el techo de la plataforma (`alerta` como R12 de cuenta);
- gasto en moneda de la cuenta contra ingresos en moneda de la oferta (convertidos o "sin tasa").

El resultado va a la sección 05 "Conciliación" del reporte.

**Tests:** un caso sintético por regla que dispara y otro que no. Además:
- Una venta huérfana se cuenta.
- Contracargos 1/100 con techo 0,9 % → alerta.
- R11 nunca devuelve una acción distinta de `candidato_escalar`.

## Dependencias

- P1 necesita M0, M10-P0 y las tablas de M6 (las ventas se pueden insertar directo en el test).
- P2 y P3 van en paralelo en la Tanda 2.
- M9 muestra `ad_recommendations`.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_ad_audit.py; python test_meta_insights.py
cd ../../meta-judge/scripts; python test_judge.py
```

El orquestador busca en `meta_insights.py` y `ad_audit.py`, sin coincidencias, los patrones `POST`, `.post(`, `ads_management` y `/adsets`, y abre `auditoria-<fecha>.html`.

## Persona

Crea un usuario de sistema solo con `ads_read` y pone el token en `.env`; nombra los anuncios con `[A<n>]`; aplica a mano en Ads Manager lo que decida.
