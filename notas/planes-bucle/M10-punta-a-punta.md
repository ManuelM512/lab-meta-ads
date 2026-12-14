# M10 — Ciclo completo simulado (punta a punta)

**Objetivo.** Demostrar sin cuentas ni red que el ciclo entero deja los estados correctos en `intel.db`: detectar el kit US → trasladar a MX → crear y firmar → oferta y activos aprobados → plan aprobado → ventas (con reembolso y webhook duplicado) → auditoría en MXN → tablero → decisión con aprendizaje.

**v1:** P0 fixtures; P1 ciclo esqueleto (fin de Tanda 1); P2 ciclo profundo y aceptación; P3 documentación. **No incluye:** probar contra Meta, Hotmart o Gumroad reales (lista de verificación previa).

## Configuración

Sin sección propia. `cycle_sim` usa una copia temporal de `infoproduct.config.json` con `fx.rates.MXN=18` (simulado), `create.support_email="soporte@example.com"`, `offer.copies_per_offer=4` (para tener 4 códigos `ad_copy` aun sin imágenes) y `sales.platform` según `--platform`.

## M10-P0 [Haiku] — Fixtures (`skills/opportunity-machine/scripts/fixtures/info/`)

Todo sintético; dominios `.example` salvo hosts de checkout en el HTML.

**`source_ads.json`**
- Mismo formato que `fixtures/ads.json`: `meta` con `country: "US"` y `language: "en"`, más `ads[]` con `ad_archive_id`, `page_name`, `body`, `title`, `link_url`, `days_active`, `copy_variant_count`, `duplicate_count`, `data_quality`.
- 12 anuncios de 5 anunciantes:
  - **WeddingKit A**: 4 anuncios con 45–120 días y 3 o más copias. `link_url` `https://weddingkit-a.example/kit`.
  - **PlannerCo**: 3 anuncios de 60 días. `https://plannerco.example/wedding`.
  - **SaaS PlanIt**: 2 anuncios con suscripción mensual. `https://planit-saas.example/pricing`.
  - 2 anunciantes irrelevantes: 2 y 1 anuncios.
- Un anuncio de WeddingKit A lleva `eu_total_reach: 10000`.

**Landings `landings/`**

| Archivo | Contenido |
|---|---|
| `kit_a.html` | Título "The Complete Wedding Planning Kit"; precio USD 27; CTA `<a href="https://pay.hotmart.com/X0000000A?off=demo1">`; "30-day money-back guarantee"; bump "Seating chart templates USD 9"; sección "What's inside" con 6 ítems |
| `kit_b.html` | USD 19; CTA `https://plannerco.gumroad.com/l/wedding`; sin garantía |
| `saas.html` | "$12/month" con CTA de prueba gratis |

`landings/map.json` asocia cada `link_url` con su archivo.

**`dest_ads_mx.json`**
- MX en español, 3 anunciantes:
  - 2 persistentes (35 y 70 días) con las palabras "plantilla" y "organizador de boda";
  - 1 de 5 días.
- Sus landings no traen precio.

**`insights/account.json`**
- `{"id": "act_000000001", "name": "Cuenta simulada", "currency": "MXN", "timezone_name": "America/Mexico_City", "account_status": 1}`

**`insights/insights_p1.json` y `insights_p2.json`**
- Forma de Graph: `{"data": [...], "paging": {"next": "insights_p2.json"}}`. En p2 no hay `next`.
- p1 cubre del 01 al 04/12/2026 (16 filas); p2, del 05 al 07 (12 filas).
- Campos: `ad_id`, `ad_name` (`"Kit boda [A1]"`…`[A4]`), `adset_id`, `campaign_id`, `date_start`, `date_stop`, `spend` e `impressions` como texto, `reach`, `frequency`, `inline_link_clicks`, `actions[]` (`link_click`, `landing_page_view`, `offsite_conversion.fb_pixel_initiate_checkout`, `offsite_conversion.fb_pixel_purchase`).
- Valores diarios:

| Anuncio | spend | impr. | clics | LPV | IC | Compras (total) |
|---|---|---|---|---|---|---|
| A1 | 250 | 5000 | 60 | 45 | 3 | 0 |
| A2 | 150 | 4000 | 56 | 42 | 4 | 10, repartidas |
| A3 | 30 | 1500 | 12 | 9 | 0 | 0 |
| A4 | 100 | 3000 | 40 | 30 | 2 | 4 (ninguna real) |

**`test_fixtures_info.py`:** todos los JSON cargan; los 3 HTML existen y `kit_a` contiene `pay.hotmart.com`; p1 + p2 = 28 filas; ningún `@` fuera de `@example`.

## M10-P1 — Ciclo esqueleto (`cycle_sim.py`, `test_cycle.py`)

```python
run_cycle(tmp: Path, platform="hotmart", provider="none", until="2026-12-07", deep=False) -> dict
approve_all_pending(conn, by="simulador") -> int        # approvals.decide(..., simulated=True); en elegir_traslado aprueba solo rank=1 y rechaza el resto con nota "simulación: un solo traslado"
```

**Pasos**
1. **Servidor local.** Levanta `http.server` en `127.0.0.1:0` sirviendo `fixtures/info/landings`. Usa `cfg.json` con `funnel_allow_private_hosts: true` y `spy_pause_s: 0`, y el hook `before:funnel` que reescribe las landings con `map.json`, igual que `test_machine.py`.
2. **Bucle del perfil.** Corre `machine.main(["run", "--profile", "infoproducto", "--niche", "wedding-fixture", "--ads-json", source_ads, "--dest-country", "MX", "--dest-ads-json", dest_ads_mx, "--provider", provider, ...dirs])`.
   - Mientras alguna etapa quede `blocked` (máximo 8 vueltas): `approve_all_pending`, y después `--resume`.
3. **Checkout y plataforma.** Tras `offer`:
   - `info_offer.set_checkout(offer, "https://pay.hotmart.com/X0000000B", "simulador")`;
   - `map_platform_product` para el principal (`P-MAIN`) y el bump (`P-BUMP`).
4. **Ventas.** `sales_sim.generate`: 12 pedidos con `utm_content` igual al código del asset que reemplaza a `[A2]`, bump del 30 %, 1 reembolso, 1 duplicado y fechas entre el 01 y el 07/12. Se escriben en la bandeja.
5. **Insights.** Reescribe los nombres de los fixtures: de `[A1]`–`[A4]` a los 4 primeros `asset_code` aprobados de tipo `ad_copy`, en orden de id. Lo guarda en `tmp` y lo pasa con `--insights-json`.
6. **Etapas finales.** Corre `--resume --stages sales,audit,board`.
7. **Decisión.** `decide.record("experiment", exp_id, "validado", by="simulador", why="ciclo simulado", lesson="kit de boda MX: valida con CPA bajo el equilibrio", lesson_scope="formato", simulated=True)`.
8. Devuelve un resumen con conteos por tabla.

**Guardas en `test_cycle.py`:** `socket.create_connection` y `httpx.Client.send` parcheados para fallar fuera de `127.0.0.1`; `machine._run_cli` lanza error si se llama.

**Aserciones**
- Ninguna etapa queda en `error`. `estimate` y las que falten pueden quedar `skipped`.
- `info_detected`: `kit_a` es hotmart con `is_infoproduct = 1`; el SaaS da 0.
- Traslado MX aprobado: `gap_class = demanda_con_espacio`; moneda MXN; el precio termina en 7 o 9.
- Producto: versión `firmado`; archivos del manifiesto existen con su sha256.
- Oferta: garantía ≥ 5 y ≥ la de la plataforma.
- Aprobaciones: todas `simulated = 1`; `info_kit.build_kit(...)["publishable"]` es False con un bloqueo que menciona "simulad".
- Ventas: 12 filas `principal`, 1 `reembolsada`, bump entre 1 y 12; `sales_events` registra el duplicado; la base no contiene `@example.com`.
- Auditoría: 28 filas en `ad_daily_metrics`; A1 → `apagar`; A2 sin `apagar`; A4 → `revisar_seguimiento`; sin R2 (plan aprobado antes del gasto).
- Experimento: antes de decidir, `decision = VALIDADO` (11 netas, 7 días, CPA ≈ 95 MXN) con estado `EN_CURSO`; después, estado `VALIDADO` y una fila más en `learnings`.
- `reportes/tablero.html` existe y contiene "SIMULADO".
- **Idempotencia.** Repetir todo el ciclo sobre la misma base no cambia los conteos de `info_*`, `sales`, `ad_daily_metrics`, `ad_recommendations` ni `approvals`.

## M10-P2 — Ciclo profundo y aceptación (edita `cycle_sim.py` y `test_cycle.py`)

`run_cycle(deep=True)` agrega:
- **Webhook real.** `sales_webhook.serve` en un hilo local. Los eventos salen de `sales_hotmart.sample_payload` y se envían por HTTP con `hottok`. Incluyen 1 con token malo (401, no entra al libro) y el duplicado (200, no agrega nada).
- **Gumroad.** Una segunda corrida con `platform="gumroad"`, usando el CSV generado por `sales_sim` vía `parse_csv` con `csv_columns` de prueba.
- **Exportación.** PDF, xlsx e imágenes si Chromium y openpyxl están disponibles. Si no, el manifiesto lleva `pendiente` y el test lo admite. Nunca `error`.
- **Originalidad.** `passed = True` y `cross_language = "no_verificable"` (`provider none`).
- **Validación (M7-P2).** El ciclo marca `provisional = True`.
- **Conciliación (M8-P3).** 0 huérfanas y A4 con `meta / real` señalado.
- **Tablero.** `board.serve` en `127.0.0.1:0`: un POST con token aprueba una pendiente que se creó a propósito.
- **Cronómetro.** < 120 s sin Chromium.

**`cycle_sim.py --report`** → `reportes/ciclo-simulado.html` (Monograph): 01 recorrido, una fila por meta M1–M9 con evidencia (consulta y conteo) y estado `ok`/`pendiente`/`falla`; 02 aprobaciones y quién las dio; 03 cobrado frente a gastado en MXN; 04 qué falta para el ciclo real (lista de verificación del plan maestro, texto fijo).

**Aceptación global** (`run_all_info_tests.py`, sin `shell`): corre con `subprocess.run([sys.executable, f])` cada `test_*.py` de `opportunity-machine/scripts` y `meta-judge/scripts`, imprime una tabla y sale con 1 si alguno falla (`SKIP` pasa, pero se lista).

## M10-P3 [Haiku] — Documentación y dependencias

- **`SKILL.md`.** Sección "Perfil infoproducto": etapas, comandos (`machine.py run --profile infoproducto`, `approvals.py`, `decide.py`, `board.py serve`, `product_build.py`, `sales_webhook.py`, `cycle_sim.py`), gates y la regla "Meta solo lectura".
- **`llms.txt`.** Módulos nuevos, tablas y comandos de prueba.
- **`AGENTS.md`.** Una línea sobre `infoproduct.config.json`: valores con fuente, nada de constantes.
- **`requirements.txt`.** Confirmar `openpyxl` como opcional, con su comentario, sin duplicarlo.
- **`.gitignore`.** Verificar que cubra `intel-data/` (bandeja de ventas, productos y kits) y `*.db`. Agregar `skills/opportunity-machine/scripts/.tmp_*/` si falta.
- **Test.** `test_docs_sync.py` comprueba que cada módulo de `info_stages.STAGE_MODULES` aparece en `SKILL.md` y en `llms.txt`.

## Dependencias

| Paquete | Cuándo | Requisitos |
|---|---|---|
| P0 | Tanda 0a | ninguno |
| P1 | Tanda 1b | todos los P1 de M1 y de M3 a M9 |
| P2 | Tanda 3b | todos los paquetes de la Tanda 2 y M9-P3 |
| P3 | al final | — |

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_fixtures_info.py; python test_cycle.py; python run_all_info_tests.py
python cycle_sim.py --report --out ../../../reportes
```

El orquestador abre `reportes/ciclo-simulado.html`, revisa que M1 a M9 estén en `ok` o en `pendiente` con motivo, y confirma con `git status` que no aparezcan `.db` ni payloads.

## Persona

El dueño lee `ciclo-simulado.html` (sección 04) y cierra la lista de verificación antes de gastar dinero real.
