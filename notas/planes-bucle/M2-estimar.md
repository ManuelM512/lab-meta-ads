# M2 — Estimar el desempeño ajeno

**Objetivo.** Cada ficha de `info_detected` recibe señales indirectas de venta. Cada señal trae un rango, una fuente y una confianza. Si no hay dato, se escribe "sin dato" con el motivo; nunca un cero.

**v1:**
- permanencia, variantes y tendencia entre capturas;
- gasto modelado solo para anuncios entregados en la UE;
- rankings de plataforma cargados a mano.

**No incluye:**
- ventas o ingresos como cifra puntual;
- leer rankings que exigen login;
- tráfico web: los checkouts comparten dominio y no distinguen productos.

**Cuándo:** se construye en la Tanda 3, cuando el ciclo ya está completo. Es deseable, no prioritario.

Común: `skills/opportunity-machine/scripts/`, tests como script plano, sin red.

## Configuración (sección `estimate`; cada hoja `{"value","source","confidence"}`)

| Clave | Valor | Fuente |
|---|---|---|
| `eu_frequency_range` | [1.2, 2.5] | opinion: no hay fuente con error medido |
| `eu_cpm_eur_range` | [4, 10] | C: Lebesgue da España en 6,65 USD; las fuentes se contradicen |
| `trend_min_gap_days` | 3 | opinion |
| `trend_up_ratio` | 1.2 | opinion |
| `trend_down_ratio` | 0.8 | opinion |
| `hotmart_temperature_band` | [30, 70] | C: blog de Hotmart, regla práctica |
| `clickbank_gravity_band` | [50, 200] | C: blog de ClickBank |

## M2-P1 — Señales y estimaciones (`perf_estimate.py`)
```python
record_activity_snapshot(conn, niche_slug) -> int
estimate_detected(conn, detected_id, info_cfg, rankings: list[dict] | None = None) -> list[dict]
load_rankings(path) -> list[dict]
run_stage(ctx) -> dict
```

**`record_activity_snapshot`.** Por cada competidor relevante (o `unknown`) del nicho cuenta sus anuncios activos. Inserta una fila en `info_estimates` con estos valores:
- `detected_id = NULL`;
- `signal = 'active_ads_snapshot'`;
- `low = high = n`;
- `unit = 'anuncios'`;
- `method = 'snapshot'`;
- `source = 'competitor:<id>'`.

No duplica si ya hay una fila del mismo día para ese competidor.

**`estimate_detected`.** Borra y reescribe las filas del `detected_id` con estas señales:

| `signal` | Cálculo | Unidad / confianza |
|---|---|---|
| `permanencia` | `low = high = max_days_active`; `method` con la etiqueta de M1 (`candidato`/`persistente`) | días / C |
| `variantes` | máximo entre `copy_variant_count` y `duplicate_count` | copias / C |
| `tendencia` | Compara los dos últimos snapshots del competidor separados por ≥ `trend_min_gap_days`. El cociente da `sube` / `estable` / `baja` según `trend_up_ratio` y `trend_down_ratio`. Con un solo snapshot: `no_data_reason = "un solo snapshot: la tendencia no se puntúa"` | cociente / C |
| `gasto_ue_modelado` | Solo si algún anuncio del producto tiene `eu_total_reach`. `low = reach × freq_min × cpm_min / 1000`, `high = reach × freq_max × cpm_max / 1000`, `method = "modelado: alcance UE × frecuencia × CPM"`. Sin reach UE: `no_data_reason = "no entregó en la UE: sin dato, no es cero"` | EUR / desconocida |
| `ranking_plataforma` | Por cada ranking cargado para el `product_key` o el `checkout_url`: `low = high = valor`, `method` = `temperatura` o `gravity`. En `source` va `manual:<captured_by>@<captured_at>` y la banda de la configuración con su lectura (`bajo_banda`, `en_banda`, `sobre_banda`). Hotmart lleva la nota "incluye reembolsos; fórmula no publicada" | — |

El resumen se guarda en `info_detected.signals_json.estimate`:
- `{"signals_with_data": n, "no_data": [...], "summary": "..."}`.
- Es texto legible. No hay número compuesto ni score nuevo.

**Formato de `rankings.json`:**
```json
[{"product_key":"https://pay.hotmart.com/X0000000A","platform":"hotmart","metric":"temperatura","value":64,
  "captured_at":"2026-12-14","captured_by":"Persona"}]
```
Una entrada sin `captured_by` o con una métrica desconocida produce `ValueError`.

**`run_stage`:**
1. Llama a `record_activity_snapshot`.
2. Estima cada ficha con `is_infoproduct = 1`.
3. Usa `--rankings-json` si existe en `ctx.args`, leído con `getattr`.
4. Devuelve `ok` con "N fichas, K con rango, M sin dato".

**`test_perf_estimate.py`.** Ingestar los fixtures y crear las fichas a mano. Aserciones:
- Con un snapshot, la tendencia tiene `no_data_reason`.
- Con dos snapshots separados por 4 días (fechas forzadas) y 4 → 6 anuncios, la tendencia es `sube`.
- Un anuncio con `eu_total_reach = 10000` da un gasto con `low < high` y el método "modelado".
- Un anuncio US da gasto sin dato, con `low` NULL y no 0.
- Un ranking con valor 64 y banda [30, 70] da `en_banda`.
- Rankings sin `captured_by` dan `ValueError`.
- Repetir la corrida no duplica filas.

## M2-P2 [Haiku] — Plantilla de rankings y reporte
- Crear `fixtures/info/rankings.example.json` con 2 entradas sintéticas.
- Crear la función `write_estimates_report(conn, niche_slug, reports_dir) -> Path` en `perf_estimate.py`. Genera `reportes/estimaciones-<slug>.html` con `common.render_page` y tres secciones:
  - 01: cómo leer y límites. Texto fijo: "la permanencia mide supervivencia, no venta"; "fuera de la UE no hay gasto".
  - 02: una tabla por producto con señal, rango, unidad, método, fuente, confianza y motivo si no hay dato.
  - 03: rankings cargados.
- `run_stage` llama a `write_estimates_report`.
- Test: el HTML contiene "sin dato" para el producto US y escapa el texto.

## Dependencias
- Requiere M1-P1 y M0.
- P2 va después de P1.
- No lo consume ninguna meta obligatoria. M3 muestra `signals_json.estimate` si existe, leído con `.get`.

## Aceptación
```powershell
cd skills/opportunity-machine/scripts
python test_perf_estimate.py; python test_product_detect.py; python test_machine.py
```
El orquestador verifica:
- `SELECT signal, low, high, no_data_reason FROM info_estimates WHERE detected_id IS NOT NULL`: cada ficha tiene filas y ninguna tiene `low=0` cuando hay `no_data_reason`.
- `reportes/estimaciones-<slug>.html` existe.

## Persona
- Carga los rankings que exigen cuenta de afiliado (temperatura de Hotmart) en `rankings.json`, con su nombre y la fecha.
- Decide si una señal alcanza; el sistema nunca dice "vende".
