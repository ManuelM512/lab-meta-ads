# M9 — Tablero de decisión

**Objetivo.** Una sola pantalla sobre `intel.db` para que una persona vea en qué etapa está cada producto, qué espera su aprobación, cómo va cada test (cobrado contra gastado) y qué recomienda el auditor. Desde ahí decide apagar, iterar, escalar o abandonar. Cada decisión queda con su porqué y genera un aprendizaje que vuelve a alimentar la detección y el traslado.

**v1:**
- P1: HTML estático más la CLI `decide.py`.
- P2: modo `serve` local con acciones.
- P3: aprendizajes que alimentan M1 y M3.

**No incluye:**
- ampliar el Command Center (otra base, sin autenticación);
- acceso remoto o multiusuario;
- gráficos con librerías JS (solo tablas y barras CSS).

## Configuración (sección `board`)
| Clave | Valor | Fuente |
|---|---|---|
| `host` | "127.0.0.1" | opinion (solo local) |
| `port` | 8092 | opinion |
| `stale_days` | 3 | opinion: auditoría vieja → aviso |
| `learning_match_min_tokens` | 2 | opinion |
| `decisions_require_why` | true | dueño |

## M9-P1 — Tablero estático y CLI de decisiones (`board.py`, `decide.py`)

```python
# board.py
collect(conn, info_cfg, niche_slug=None) -> dict
render(data: dict, token: str | None = None) -> str
write_board(conn, info_cfg, reports_dir, niche_slug=None) -> Path      # reportes/tablero.html
run_stage(ctx) -> dict
# decide.py
DECISIONS = {"product": ["abandonar","seguir","validar","escalar"],
             "ad": ["apagar","iterar_creativo","mantener","escalar"],
             "experiment": ["matar","iterar","seguir","validado"],
             "recommendation": ["aceptar","descartar"]}
record(conn, subject_type, subject_id, decision, by, why, lesson="", lesson_scope="", evidence=None,
       recommendation_id=None, simulated=False) -> int
```

**`collect`** devuelve:
- `pipeline`: para cada nicho origen, sus fichas detectadas, traslados, productos (`lifecycle`), ofertas y experimentos, con su etapa actual. La etapa actual es la más avanzada con dato.
- `approvals`: `approvals.pending()` agrupadas por gate, con enlace al reporte que hay que leer (control, kit, plan).
- `tests`: por experimento:
  - gasto en la moneda de la cuenta;
  - cobrado neto y pedidos, con `sales_core.summary`;
  - reembolsos y contracargos;
  - CPA real;
  - CPA objetivo y de equilibrio;
  - posterior `p_le_breakeven`;
  - decisión recomendada de `metrics_json`;
  - `provisional`.
- `recommendations`: `ad_recommendations` pendientes, ordenadas por acción (`apagar` primero).
- `alerts`, en estos casos:
  - auditoría con más de `stale_days`;
  - cuenta inactiva;
  - ventas huérfanas;
  - gasto sin plan aprobado;
  - kits con aprobaciones simuladas.
- `decisions`: las últimas 20, con su porqué.

**`render`.** Monograph, `common.render_page` y `reportes/theme.css`. Secciones:
1. 01 Qué espera tu decisión: aprobaciones y recomendaciones.
2. 02 Tests en curso: cobrado contra gastado, en una barra CSS por experimento.
3. 03 Embudo de productos por etapa.
4. 04 Alertas.
5. 05 Decisiones y aprendizajes.

Reglas de presentación:
- Cada cifra muestra su moneda.
- Lo simulado lleva la etiqueta "SIMULADO".
- Todo texto viene escapado.
- Sin `token`, no hay botones; cada ítem muestra el comando `decide.py` exacto para copiar.

**`record`:**
- `why` es obligatorio si `decisions_require_why`.
- `by` no puede ser `maquina`.
- La decisión tiene que estar en `DECISIONS[subject_type]`. Si no, `ValueError`.

Efectos:

| Decisión | Efecto |
|---|---|
| product `abandonar` | `lifecycle='abandonado'` |
| product `validar` | `lifecycle='validado'` |
| product `escalar` | `lifecycle='escalando'` y nota "escalar a mano +20–30 %" |
| experiment `matar` | `MATADO` |
| experiment `validado` | `VALIDADO` |
| experiment `iterar` | `ITERANDO` |
| recommendation | marca `aceptada` o `descartada` y enlaza `decision_id` |
| ad | solo registro: no toca Meta |

- Si hay `lesson`, inserta en `learnings` (tabla existente: `niche_slug, created_at, scope, rule, evidence_level, n, source_experiment_id`) con `rule=lesson`, `scope=lesson_scope`, `evidence_level='decision:<id>'`, `n` = pedidos reales del sujeto y `source_experiment_id` si aplica. Sin columnas nuevas.
- `lesson_scope` toma uno de `nicho`, `formato`, `pais`, `plataforma` o `angulo`.

**CLI:**
```
decide.py list [--db] [--niche]
decide.py record --subject product --id 3 --decision abandonar --by X --why "..." [--lesson "..." --scope formato] [--recommendation 12]
```

**`test_board.py`, `test_decide.py`.** Base con datos sintéticos por inserción directa.

Tablero:
- `collect` agrupa 2 aprobaciones pendientes por gate.
- El test muestra cobrado y gastado en MXN.
- Con una auditoría de hace 5 días aparece la alerta.
- El HTML escapa `<script>` en el nombre del producto.
- Sin token no hay `<form`.
- Lo simulado aparece rotulado.

Decisiones:
- `record` sin `why` lanza `ValueError`.
- Con `by='maquina'` lanza `ValueError`.
- `abandonar` cambia `lifecycle`.
- Con `lesson` crea 1 fila en `learnings`.
- Aceptar una recomendación la enlaza.
- La decisión `escalar` de un ad no importa httpx ni toca la red: se verifica con un monkeypatch de `httpx.Client` que lanza error.

## M9-P2 — Modo `serve` (edita `board.py`)

`serve(db, info_cfg, host=None, port=None)` con `ThreadingHTTPServer`.

**Arranque:**
- Si el host no es `127.0.0.1`, `localhost` ni `::1`, termina con exit 2.
- Genera un token con `secrets.token_urlsafe(24)` y lo imprime una vez en consola junto con la URL.

**Rutas:**
- `GET /`: tablero con formularios que llevan el token en un campo oculto.
- `POST /approve` y `POST /reject`: `approval_id`, `by`, `note` → `approvals.decide`.
- `POST /decide`: campos de `record`.

**Seguridad:**
- Token inválido → 403.
- `Origin` o `Referer` presente y distinto del host → 403.
- Cuerpo mayor a 64 KB → 413.
- Respuestas con `Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'`.
- Después de un POST, 303 a `/`.
- Los errores de validación se muestran escapados.

**Tests** con un servidor real en `127.0.0.1:0`:
- GET → 200 con el título.
- POST sin token → 403.
- POST con token aprueba y la fila queda `aprobado` con `decided_by`.
- `Origin: http://evil.example` → 403.
- `host="0.0.0.0"` → exit 2.

## M9-P3 — Aprendizajes que alimentan detect y transfer (`learnings_feed.py`)

```python
relevant_learnings(conn, scope: str, key: str, info_cfg) -> list[dict]
annotate_detected(conn, niche_slug, info_cfg) -> int
annotate_transfers(conn, niche_slug, info_cfg) -> int
```

- Coincidencia: tokens normalizados con `intel_db._norm`, al menos `learning_match_min_tokens` en común entre el aprendizaje y el formato, país, plataforma o promesa del candidato.
- Resultado: agrega `signals_json.learnings` (en detected) y `reasons_json.learnings` (en transfers) con `[{"learning_id","text","scope"}]`.
- **No reordena ni descarta.** Solo muestra; la persona decide.
- Enganche: `product_detect.run_stage` y `transfer.run_stage` llaman a `_try("learnings_feed", ...)` al final. Si M1-P1 y M3-P1 no dejaron ese gancho, este paquete agrega las 2 líneas en cada uno (único cambio permitido en esos archivos).
- El tablero muestra los aprendizajes aplicados.

**Tests:**
- El aprendizaje "plantillas de boda en MX: CPA alto por precio" aparece en un traslado MX con formato plantilla y no aparece en uno CO de checklist.
- El orden (`rank`) no cambia.

## Dependencias

- P1 necesita M0 y, para leer, las tablas de M3 a M8. Usa `sales_core.summary` por import perezoso; si falta, suma `sales` directamente.
- P2 va en la Tanda 2.
- P3 va en la Tanda 3, después de M1-P2 y M3-P2.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_board.py; python test_decide.py; python test_board_serve.py; python test_learnings_feed.py
python board.py --db .tmp_m9/intel.db --out ../../../reportes
```

El orquestador abre `reportes/tablero.html` y comprueba las 5 secciones y la etiqueta SIMULADO.

## Persona

- Usa el tablero a diario.
- Aprueba en lote, por gate.
- Toma cada decisión con su porqué y escribe la lección.
- Es la única que cambia el estado de un producto o experimento a terminal.
