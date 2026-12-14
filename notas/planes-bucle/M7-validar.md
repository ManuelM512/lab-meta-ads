# M7 — Validar

**Objetivo:**
- Plan de test con los criterios de muerte registrados antes de gastar. Una persona lo aprueba.
- Scorecard de infoproducto que decide con el retorno real cobrado: ventas netas de reembolsos contra el CPA de equilibrio, usando intervalos.

**Alcance v1:**
- P1: plan, gate, recolección de métricas desde la base y decisión central.
- P2: control del seguimiento, diagnóstico por tramo del embudo, cifras provisorias, reembolsos y reporte del plan.

**No incluye:**
- Ejecutar el test en Meta.
- Escalar.
- Cerrar el experimento sin una persona: el scorecard **recomienda**; el cierre lo hace `decide.py` (M9).

## Configuración (sección `validate`)

| Clave | Valor | Fuente |
|---|---|---|
| `kill_spend_multiple` | 3 | B, informes 06 y 07 |
| `look_spend_multiple` | 1.5 | B |
| `min_days_decide` | 5 | B, Coinis |
| `min_days_validate` | 7 | B |
| `min_purchases_validate` | 10 | B; la fuente habla de 10 a 15 por variante, acá se aplica como mínimo por producto |
| `pass_prob` | 0.8 | C, propuesta del informe 07 |
| `cpa_over_target_kill` | 0.5 desde el día 10 | B |
| `product_kill_creatives` | 3 | dueño |
| `budget_cap_usd` | 300 | dueño; se convierte con `fx.rates` |
| `refund_rate_max` | 0.10 | dueño |
| `refund_min_orders` | 10 | opinión |
| `daily_budget_multiple` | 2 | B/C; las fuentes se contradicen (2-3×, 5×, 10× el CPA objetivo, o 20 USD/día) |
| `learning_events_week` | 50 | consenso |

## M7-P1 — Plan, gate y decisión central (`info_test_plan.py`, `info_scorecard.py`)

```python
# info_test_plan.py
kill_criteria_info(econ: dict, info_cfg) -> list[dict]
plan_for_offer(conn, offer_id, info_cfg) -> int
run_stage(ctx) -> dict
# info_scorecard.py
collect_metrics(conn, experiment_id, info_cfg, until: str | None = None) -> dict
evaluate_info(conn, experiment_id, metrics: dict | None, cfg, force=False) -> dict
```

**Plan.**
- `plan_for_offer` crea `experiments` con:
  - `profile='infoproducto'`, `funnel_type='checkout_directo'`, `info_offer_id`, `metric_primary='cpa_real'`;
  - `budget_cap_usd`: el tope ya convertido a la moneda de la oferta; la moneda va en `posterior_json.currency`;
  - `hypothesis`, `status='PLANIFICADO'`.
- En `kill_criteria_json` cada criterio es `{"id","scope":"anuncio|producto","metric","op","value","note"}`, con los valores ya calculados en moneda desde `info_economics.unit_economics`:
  - **K1** anuncio: gasto ≥ `kill_spend_multiple` × CPA objetivo y compras reales = 0.
  - **K2** anuncio: desde el día 10, CPA > objetivo × (1 + `cpa_over_target_kill`).
  - **K3** producto: anuncios con K1 o K2 ≥ `product_kill_creatives`.
  - **K4** producto: gasto ≥ tope, compras < `min_purchases_validate` y P(CPA ≤ equilibrio) < 0,5.
  - **K5** producto: con `orders ≥ refund_min_orders`, reembolsos > `refund_rate_max`.
- `posterior_json.plan` guarda: `target_cpa`, `breakeven_cpa`, `daily_budget = daily_budget_multiple × target_cpa` por conjunto, `asset_codes` aprobados y `min_days`.
- Si la oferta no tiene piezas aprobadas, `ValueError`.

**Gate.**
- `run_stage` busca ofertas con al menos una pieza aprobada y sin experimento, y crea el plan.
- Después pide `aprobar_plan_test` con snapshot `{kill_criteria, budget_cap, currency, asset_codes}`.
- Devuelve `blocked` hasta que la aprobación llegue. Si el plan cambia, el hash cambia y la aprobación caduca.

**Métricas.** `collect_metrics`:
- Suma `ad_daily_metrics` de los anuncios cuyo `ad_entities.asset_code` pertenece a la oferta: `spend`, `impressions`, `link_clicks`, `landing_page_views`, `initiate_checkouts`, `meta_purchases` y `per_ad`.
- Toma de `sales` las ventas de la oferta: `orders` aprobadas y netas de reembolso, `gross`, `net`, `refunds`, `bump_orders`, y `purchases_real` por anuncio vía `utm_content`.
- Calcula `days` desde la primera fecha con gasto.
- Si `metrics` viene informado (JSON manual con las mismas claves), se usa ese en lugar del de la base.

**Decisión** (`evaluate_info`), en este orden:
1. **`SIN_DATOS`**: no hay gasto.
2. **`SEGUIR`**: `days < min_days_decide`. Igual se listan los K1.
3. **`MATAR_PRODUCTO`**: disparó K3, K4 o K5.
4. **`VALIDADO`**: `orders ≥ min_purchases_validate`, `days ≥ min_days_validate` y `info_stats.cpa_posterior(orders, spend)["p_le"](breakeven_cpa) ≥ pass_prob`.
5. **`SEGUIR`** en cualquier otro caso.

Siempre devuelve `ads_to_kill` (K1 y K2), el posterior (`ci90`, `p_le_breakeven`, `p_le_target`) y el motivo legible.

**Qué se guarda.** `metrics_json`, `posterior_json` y `decision`. El `status` queda `EN_CURSO` y no se escribe en `learnings`: eso lo hace M9 cuando una persona decide.

**`test_info_scorecard.py`** (casos de la evaluación, sección 4.3):
- 40 ventas a CPA 7,5 con ticket de 47 y 8 días → `VALIDADO`.
- Ticket 47, CPA 25, 20 ventas, 8 días, Hotmart → `VALIDADO`, nunca `MATAR`.
- 3 ventas con 90 de gasto → `SEGUIR`.
- 0 ventas en 4 anuncios de 62,5 cada uno con CPA objetivo 18 → K1 en los 4 y K3 → `MATAR_PRODUCTO`.
- Día 3 con 0 ventas → `SEGUIR` y K1 listado.
- `collect_metrics` sobre los fixtures de M10-P0 cargados más ventas del simulador da totales iguales a la suma manual.
- Una oferta sin piezas aprobadas → `ValueError`.
- Delegación: `validation_scorecard.evaluate` sobre un experimento infoproducto devuelve el resultado de `evaluate_info`.

## M7-P2 — Seguimiento, embudo, provisorios y reporte (editar ambos módulos)

**Control de seguimiento**, antes del paso 3:
- Si `meta_purchases / orders > audit.meta_vs_real_alert` (1,40), o si `orders = 0` y `meta_purchases ≥ 3`, la decisión es `REVISAR_SEGUIMIENTO`. Las muertes quedan suspendidas, porque el informe 07 pide revisar el seguimiento antes de matar.

**Diagnóstico por tramo** en lugar del `SEGUIR` final, con los umbrales de `audit`:
- CTR de enlace < `ctr_link_min_pct` → `ITERAR_CREATIVO`.
- LPV / clics < `lpv_rate_min` → `ITERAR_PAGINA`.
- Inicios de pago / LPV < `ic_rate_min` → `ITERAR_OFERTA`.
- Inicios de pago sanos y compras bajas → `REVISAR_CHECKOUT`.

**Provisorio:** `provisional=true` si alguna venta contada está dentro de los días de garantía de la oferta. El reporte lo muestra como "cifra provisoria".

**Aprendizaje limitado:** si las compras por semana son menos que `learning_events_week`, se marca `learning_limited=true` (texto: "no sacar conclusiones fuertes por anuncio").

**Reporte** `reportes/plan-test-<exp>.html`:
- 01 Hipótesis y economía (equilibrio, objetivo, tope).
- 02 Criterios de muerte en lenguaje llano.
- 03 Presupuesto diario y estructura sugerida (3 a 5 anuncios por conjunto, público amplio, objetivo Compra), con enlace a la `upload-guide.html` de M5.
- 04 Última evaluación, si existe.

Se genera en `plan_for_offer` y en cada `evaluate_info`.

Tests:
- Meta 10 y reales 5 → `REVISAR_SEGUIMIENTO` sin K3.
- LPV 50 % → `ITERAR_PAGINA`.
- Una venta de ayer con garantía de 15 días → `provisional`.
- Reembolsos del 30 % con 12 pedidos → `MATAR_PRODUCTO` por K5.
- El reporte existe y escapa el texto.

## Dependencias

- P1 necesita M0 (P1, P2 y P4), M5-P1 (piezas y `asset_code`) y las tablas de M6 y M8 (ya creadas en M0). No necesita los módulos de M6 ni de M8.
- P2 va en la Tanda 2.
- M8-P1 llama a `evaluate_info` por import perezoso al final de `audit`.
- M9 cierra el experimento con la decisión de una persona.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_info_test_plan.py; python test_info_scorecard.py; python test_validation_scorecard.py
python machine.py evaluate --niche <slug> --metrics-json fixtures/info/metrics_validado.json --db .tmp_m7/intel.db
```

`fixtures/info/metrics_validado.json` lo crea P1 con el caso de las 40 ventas. El orquestador verifica que la salida diga `VALIDADO` y que el experimento siga `EN_CURSO`.

## Persona

- Aprueba el plan, el tope y los criterios con `aprobar_plan_test`. Sin esa aprobación no hay gasto.
- Lee la recomendación y decide en M9.
