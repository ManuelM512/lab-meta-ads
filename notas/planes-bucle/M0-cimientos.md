# M0 — Cimientos de infoproducto

**Objetivo:** esquema, aprobaciones, configuración con fuente, economía y estadística compartidas, perfil `infoproducto` en el runner, y corregir lo que hoy decide mal. **No incluye:** etapas nuevas.

**Común a todos los paquetes:** carpeta `skills/opportunity-machine/scripts/`; tests como script plano con `assert`; DB en `.tmp_test_<mod>/`, borrada al final; sin red; `encoding="utf-8"`.

## M0-P1 — Esquema y aprobaciones

`info_schema.py`, `init_info_schema(conn)`:
- Idempotente; usa `intel_db._ensure_column`.
- Se invoca al final de `intel_db.init_schema`.
- `id` = INTEGER PK AUTOINCREMENT.
- Tipos: REAL para montos y tasas; INTEGER para `*_id`, conteos, días y flags; el resto TEXT.
- Valores por defecto: `status` arranca en `detectado` (detected), `propuesto` (transfers), `generado` (versions), `borrador` (offers, assets) y `pendiente` (approvals, recommendations); `lifecycle` en `en_creacion`; `simulated` en 0.

Columnas nuevas en tablas existentes:
- `niches`: `business_profile` (default `'b2b'`), `parent_slug`.
- `experiments`: `profile` (default `'b2b'`), `funnel_type` (default `'quiz'`), `info_offer_id`.

```
info_detected(id, niche_slug, product_key, competitor_id, landing_id, ad_ids_json, source_country, language, checkout_platform,
  checkout_url, is_infoproduct, infoproduct_confidence, format, promise, price_amount, price_currency, guarantee_days, order_bump,
  upsell, bonuses_json, syllabus_json, evidence_json, signals_json, status, created_at, updated_at, UNIQUE(niche_slug, product_key))
info_estimates(id, detected_id, estimated_at, signal, low, high, unit, method, source, confidence, no_data_reason)
info_transfers(id, detected_id, kind, source_country, target_country, target_language, target_industry, dest_niche_slug, gap_json,
  gap_class, price_amount, price_currency, price_json, promise_adapted, rank, reasons_json, status, created_at,
  UNIQUE(detected_id, kind, target_country, target_industry))
info_products(id, transfer_id, niche_slug, name, format, language, locale, lifecycle, current_version_id, created_at)
info_product_versions(id, product_id, version, outline_json, content_dir, files_json, originality_json, facts_json, qa_json,
  provenance_json, status, created_at, UNIQUE(product_id, version))
info_offers(id, product_id, version_id, niche_slug, platform, currency, price, bump_name, bump_price, upsell_name, upsell_price,
  guarantee_days, checkout_url, offer_json, lint_json, status, created_at)
info_claims(id, offer_id, kind, text, source, lint_json, UNIQUE(offer_id, text))
info_assets(id, offer_id, asset_code UNIQUE, kind, variant, path, sha256, text_json, spec_json, lint_json, status, created_at)
approvals(id, niche_slug, subject_type, subject_id, gate, snapshot_sha256, status, requested_by, requested_at, decided_by,
  decided_at, note, simulated, UNIQUE(subject_type, subject_id, gate, snapshot_sha256))
platform_products(platform, external_product_id, offer_id, role, PRIMARY KEY(platform, external_product_id))
sales_events(id, platform, event_id, transaction_id, event_type, external_product_id, amount, currency, occurred_at, received_at,
  signature_ok, source, raw_redacted_json, UNIQUE(platform, event_id))
sales(id, platform, transaction_id, role, offer_id, external_product_id, gross, fee, currency, status, approved_at, refunded_at,
  buyer_hash, utm_content, simulated, UNIQUE(platform, transaction_id, role))
ad_accounts(account_id PK, name, currency, timezone_name, account_status, disable_reason, checked_at)
ad_entities(ad_id PK, account_id, adset_id, campaign_id, name, effective_status, review_feedback_json, asset_code, updated_at)
ad_daily_metrics(account_id, ad_id, date, currency, spend, impressions, reach, frequency, link_clicks, landing_page_views,
  initiate_checkouts, purchases, purchase_value, video_3s, thruplays, attribution_json, source, fetched_at,
  PRIMARY KEY(account_id, ad_id, date))
ad_recommendations(id, run_date, ad_id, level, action, rule_id, reason, metrics_json, status, decision_id, UNIQUE(run_date, ad_id, rule_id))
decisions(id, niche_slug, subject_type, subject_id, decision, decided_by, decided_at, why, lesson, lesson_scope, evidence_json,
  recommendation_id, simulated)
```

`approvals.py`:
```python
GATES = {"elegir_traslado": "transfer", "firmar_producto": "product_version", "aprobar_promesa": "claim",
         "aprobar_pieza": "asset", "aprobar_plan_test": "experiment"}
content_hash(obj) -> str   # sha256 de json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":"))
request(conn, niche_slug, subject_type, subject_id, gate, snapshot, requested_by="maquina", note="") -> int
decide(conn, approval_id, status, decided_by, note="", simulated=False) -> dict
is_approved(conn, subject_type, subject_id, gate, snapshot, allow_simulated=True) -> bool
pending(conn, niche_slug=None) -> list[dict]
```

Reglas:
- `request` es idempotente.
- Un hash nuevo pasa a `caducado` las pendientes previas del mismo sujeto y gate.
- `decide` acepta solo `aprobado` o `rechazado`.
- `decided_by` no puede estar vacío ni ser `maquina`.
- Un rechazo exige nota.
- Si el gate no corresponde al sujeto: `ValueError`.

CLI: `pending`, `approve --id --by [--note]`, `reject --id --by --note`; todos aceptan `--db`.

Tests (`test_info_schema.py`, `test_approvals.py`):
- Migrar dos veces una DB vieja funciona y deja `'b2b'`.
- Pedir dos veces lo mismo devuelve el mismo id.
- Un contenido nuevo deja la pendiente anterior en `caducado`.
- `is_approved` es falso con otro hash.
- Aprobar como `maquina` o rechazar sin nota da `ValueError`.

## M0-P2 — Configuración, economía y estadística

`infoproduct.config.json`:
- Cada hoja es `{"value","source","confidence"}`, con `confidence` en A, B, C, opinion o dueño.
- Valores propios:
  - `profile.billing` one_time; `profile.funnel_type` checkout_directo.
  - `economics.bump_take_rate` 0.20 (B); `upsell_take_rate` 0.0 (dueño); `refund_rate_assumed` 0.08 (dueño); `tax_rate` 0.0 (dueño); `target_cpa_factor` 0.8 (opinion).
  - `fx.rates`: vacío; se carga a mano con fecha.
- Resto de las secciones: exactamente los apartados "Configuración" de los planes M1 a M9.

`info_config.py`: `load_info_config(path=None)`, `val(cfg, dotted, default=None)`, `meta(cfg, dotted)`.

`info_economics.py`:
```python
platform_fee(price, currency, platform, cfg) -> float   # % + fijo en USD convertido por fx.rates; sin tasa -> ValueError
unit_economics(price, bump_price, currency, platform, cfg, upsell_price=0.0) ->
  {"aov","fees","refunds","taxes","net_per_order","breakeven_cpa","target_cpa","breakeven_roas","fixed_fee_share"}
```
- `aov` = precio + tasa × bump + tasa × upsell.
- `breakeven_cpa` = neto por pedido.
- `target_cpa` = `breakeven_cpa` × `target_cpa_factor`.
- `breakeven_roas` = `aov` / neto.

`info_stats.py` (solo `math`):
- `gamma_cdf(x, k, theta)`.
- `cpa_posterior(purchases, spend, a0=1.0, b0=0.0) -> {"p_le": fn(t), "ci90": [lo, hi], "point"}`, modelo Gamma-Poisson.

Tests:
- Toda hoja tiene `source`.
- 27 + bump de 9 da AOV 28,80, y el CPA de equilibrio coincide con el cálculo manual (±0,01).
- Un ticket de 7 USD da `fixed_fee_share` > 0,05.
- 40 compras con gasto 300: el ci90 contiene 7,5.
- 0 compras: `p_le(10)` < 0,5.

## M0-P3 — Score (`niche_score.py`)

1. Defecto 9: quitar `no_price` de `_c_offer_gap`; en la confianza, contar solo landings con precio o garantía extraídos.
2. `_c_demand`: a partir de `demand_crowded_n` (15, opinion) multiplicar por `max(demand_floor_ratio 0.3, crowded_n/n)`.
3. Con menos de `headroom_min_advertisers` y el gate de dolor cumplido: `DESCARTAR` pasa a `INVESTIGAR` con el motivo "pocos anunciantes: hueco o falta de demanda".
4. Defecto 10: contar dolores distintos (`intel_db._norm`) de al menos `pain_min_words` (6); el gate pide `pain_gate_min` (3).

Claves en `machine.config.json`, con default en el código.

Tests:
- Sin extracción el score es ≤ que con extracción.
- 40 anunciantes ≠ `ATACAR`.
- 3 anunciantes con dolor ≠ `DESCARTAR`.
- 10 títulos iguales cuentan como 1 evidencia.

## M0-P4 — Scorecard (`validation_scorecard.py`), después de P1 y P2

1. Defecto 11: `_rate_gate` da `FALLA` con menos de `MIN_CONVERSIONS` cuando `trials ≥ min_trials` y `p_ge_threshold ≤ fail_prob`.
2. Defecto 12: G3a pasa solo si `info_stats.cpa_posterior` da P(CPA ≤ cpa_max) ≥ `pass_prob`.
3. Con `funnel_type='checkout_directo'`: G2a `NO_APLICA` y `plan_requirements` sin quiz.
4. Con `profile='infoproducto'`: `evaluate` delega en `info_scorecard.evaluate_info(conn, experiment_id, metrics, cfg, force)` (import perezoso). Si el módulo falta: `ValueError`.

Tests:
- 0 de 2.000 con USD 250 ≠ `SEGUIR_MIDIENDO`.
- 3 preventas con USD 90 ≠ `CONSTRUIR`.
- Checkout directo deja G2a en `NO_APLICA`.
- Los tests viejos pasan.

## M0-P5 — Juez (`skills/meta-judge/scripts/judge.py`)

- `--currency`: por defecto el del JSON; los montos se muestran con su código.
- `--target-cpa X`: `max_cpa = X` y `max_spend_no_sale = 3X` (B).
- Moneda distinta de USD sin objetivo: exit 2 con "definir --target-cpa en <moneda>".
- `--scale-min-purchases`: default 10.
- `append_memory`: reemplaza la misma `(date, ad_id)` en vez de duplicarla.
- `GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")`.

Tests:
- Pesos con gasto 4.000, 8 compras y objetivo 1.000 ≠ `APAGAR`.
- 2 compras ≠ `ESCALAR`.
- 3 corridas dejan 1 fila por anuncio y día.
- Moneda no USD sin objetivo da exit 2.

## M0-P6 — Perfil en el runner, después de P1 y P2

`info_stages.py`:
- `INFO_STAGES` y `STAGE_MODULES`, según el plan maestro.
- `resolve(name)` devuelve `None` solo si falta ese módulo (`ModuleNotFoundError.name` coincide); cualquier otro error se propaga.

`machine.py`:
- Flags: `--profile {b2b,infoproducto}` (default b2b), `--info-config`, `--dest-country` (nargs+), `--dest-queries` (nargs+), `--dest-ads-json` (nargs+), `--target-industry`, `--sales-inbox`, `--insights-json` (nargs+), `--live-meta`.
- Con el perfil infoproducto: marca `business_profile`, carga `ctx.info_cfg` y recorre `INFO_STAGES`.
- Etapa sin módulo: `skipped` con "módulo X no disponible".
- `_select_stages`, `status` y `write_index` usan las etapas del perfil.

`offer_forge.forge`: si cae a la plantilla tras un fallo de IA, devuelve `fallback_used: True` y `stage_forge` queda `partial` (defecto 13).

Tests:
- Perfil infoproducto sin módulos: exit 0, todo `skipped`.
- `--stages detect` solo con ese perfil.
- El perfil b2b queda igual.
- El fallback queda `partial`.

## Dependencias y aceptación

P1, P2, P3 y P5 en paralelo, junto con M10-P0 (fixtures); P4 y P6 después.

```powershell
cd skills/opportunity-machine/scripts
python test_info_schema.py; python test_approvals.py; python test_info_config.py; python test_info_economics.py; python test_info_stats.py
python test_niche_score.py; python test_validation_scorecard.py; python test_machine.py; python test_offer_forge.py
cd ../../meta-judge/scripts; python test_judge.py
```

**Persona:** fija los valores marcados `dueño`.
