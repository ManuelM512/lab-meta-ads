# Revisión de implementación — commits 4cef059, e53cc22 y 46919b1 (base interna para agentes)

> Entregable humano v3: `reportes/revision-implementacion-2026-12-12-v3.html` (Dossier 09, Monograph, local/gitignored).
> La v2 es `reportes/revision-implementacion-2026-12-12-v2.html`; la v1 histórica es `reportes/revision-implementacion-2026-12-12.html`.
> **Actualización:** los tres P0 de la sección “Tres bugs de integridad” fueron corregidos en `e53cc22`.
> Ver la sección “Actualización v2” al final. No mostrar crudo al usuario.

## Contexto

Commit `4cef059`: “implement all 9 P0/P1/P2 upgrades”. 19 archivos, +1.935/−271. Implementa:
fingerprint/dedupe/snapshots, reach UE, `fbc`/`fbp` + LTV, `Purchase` offline, Juez Bayes + claims,
objection miner, teardown v2, offers/experiments, quiz parcial + drop-off.

## Tests ejecutados (12/12/2026)

- `test_ad_spy.py`: **falla en DSH** (`sqlite3.OperationalError` en `test_ad_spy.py:74`) por ACL de `tempfile.mkdtemp`.
  Con un tempdir normal: **pasa**.
- `test_command_center.py`: **falla en DSH** (mismo motivo, `db.py:144` vía `seed_demo.py:23`).
  Con un tempdir normal: **10/10 pasa**.
- `node test_quiz.mjs`: pasa.
- `test_server.py` (Build 04): 6/6 pasa.
- `objection_miner.py --provider heuristic`: pasa (10 comentarios → 7 clústeres).
- `judge.py --claims-file`: pasa; un anuncio con “garantizados” devuelve `CLAIM_BLOQUEADO`.
- Smoke `teardown_video.py --provider none`: pasa; `video_features` con cortes, RMS, speech ratio, WPS.
- Dos `POST /api/ingest/quiz-event` idénticos: **falla** → dos deals (`deal_id 11` y `12`).
- Dedupe sobre `ads.json` reales: `taller-es` 0 grupos, `holded-es` 0, `tekmetric` 1 → no agrupa variantes por copy.

## Tres bugs de integridad (P0)

1. **Deals duplicados** (`app.py:433`): inserta un deal por cada evento con email. Dos POST idénticos → dos deals,
   doble Caja Real y dos `Purchase` con `event_id` distinto. Fix: `session_id` en `deals` + upsert/idempotencia.
2. **LTV inflado** (`server.mjs:84-87`): `max(baseLtv, monthlyWaste*2)`. Config LTV $1.800 → lead alto $3.652;
   para un producto de $49 es 74×. Fix: `value = LTV × close_rate`; waste solo para score/copy.
3. **Variantes mal contadas** (`spy_meta.py:168-200`): fingerprint incluye media. Holded 8 anuncios mismo copy →
   `variations_count [2,1,1,1,1,1,1,1]`; Kordata 3 → `[1,1,1]`; Blackgps 4 → `[26,26,1,1]`.
   Fix: `copy_fingerprint = sha256(page_id + body_normalizado)` + `variant_count` de media distintos.

## Problemas medios

- `public/index.html:113`: score `${prev.score}/100` con máximo real 120.
- `judge.py:108-110`: modo live deja `angle`/`hook_0_3s` vacíos y no trae copy → claims linter no corre en producción.
- `quiz.config.json:7`: `defaultCountryCode = 598` fijo; corrompe teléfonos de ES/AR sin `+`.
- `spy_meta.py:373`: `data_quality = missing` para todo anuncio sin reach UE, incluso US/AR/UY (debería ser `not_applicable`).
- `app.py:152/248`: `margin_pct` sin validar; 75 en vez de 0,75 → max CPA 25× LTV.
- `judge.py:354-358`: CI y `expected_loss_usd` se calculan; el HTML muestra `P>tope` (`:466`) y la pérdida solo en el texto de `APAGAR`; el intervalo de credibilidad no aparece.
- `public/index.html`: no hay formularios para crear ofertas/experimentos; solo tablas de lectura.
- `objection_miner.py:195`: `href` escapa HTML pero no valida esquema (`javascript:`).

## Gaps vs. dossier 08

- Comentarios de anuncios de Meta: no implementado; solo `--input-json` y `--subreddits` (Reddit).
- OCR determinista: no implementado; el OCR lo hace el modelo multimodal y con `--provider none` no existe.
- Incrementalidad/holdout: no implementado.
- Experimentos no conectados al Juez (sin evaluación automática de `kill_criterion`).
- Cookies `_fbc`/`_fbp`: se leen, no se generan; sin pixel, `fbp` vacío.

## Doc drift

- `skills/meta-judge/SKILL.md`: tabla de decisión vieja (CPA fijo), sin Bayes/`MUESTRA_INSUFICIENTE`/`CLAIM_BLOQUEADO`.
- `llms.txt:73`: Offline Conversions figura como “planned”, ya está implementado.
- `README.md`: “7 Builds” con 02b; “OCR” y “LTV dinámico” sin matices.
- `skills/ad-spy/SKILL.md`: sin fingerprint/dedupe/snapshots/`--fetch-eu-reach`/`data_quality`.
- `AGENTS.md` Build 06: el comando no prueba el claims linter (los sample ads no disparan patrones).

## Prioridad

- **P0:** idempotencia de deals; `value = LTV × close_rate`; `copy_fingerprint` + `variant_count`.
- **P1:** claims live con copy real; UI de ofertas/experimentos; país de teléfono/E.164; `data_quality` no aplica;
  validar `margin_pct`; mostrar CI/pérdida esperada.
- **P2:** comentarios de Meta; OCR local; incrementalidad; conectar experimentos al Juez; doc/tests.

## Actualización v2 (commits e53cc22 + 46919b1)

**6/6 comandos pasan** (incluidos los dos que fallaban por ACL; ahora usan `.tmp_test_*` local).

P0 cerrados:
- **Idempotencia:** `session_id` + índice único parcial + fallback email+anuncio; `deduped` en respuesta.
  Test 12/12; probe con sesiones distintas → mismo `deal_id`.
- **LTV:** `value = LTV × close_rate` ($1.800 × 0,25 = $450); `monthlyWaste` solo para copy/ROI.
  `maxScore` dinámico (120); `_fbp`/`_fbc` first-party; teléfono con selector de país.
- **Variantes:** `copy_fingerprint` + `copy_variant_count`; datos reales Holded 8, Software Andes 2, Blackgps 4.

También:
- Claims live hidrata `creative{body,title}` (parcial: no cubre `object_story_spec`).
- UI de ofertas/experimentos + validación `margin_pct` 0–1 (422 con 75).
- Objection miner con Meta GraphQL/DOM/TXT, gate login/CAPTCHA y URLs sanitizadas.
- Docs (README, llms, SKILLs) actualizadas.

Pendientes v2:
1. Idempotencia bajo concurrencia (posible 500 por índice único; email+anuncio sin unique).
2. Claims live best-effort: `object_story_spec` + warning si no hay copy; falta test live.
3. Extractor Meta sin E2E Playwright; `--ads-json` usa permalinks de Ad Library (no exponen comentarios).
4. Cookies `_fbp`/`_fbc` sin consentimiento (GDPR en ES/UE).
5. `copy_fingerprint`/`copy_variant_count` no persistidos en `ad_snapshots`.
6. Teléfono: `00` internacional y 0 de tronco tras código de país.
7. Juez: `MANTENER` con CPA > 1,5× tope y n=1.
8. CLI de objeciones sin validación de esquema (JSON del LLM).

## Veredicto final (12/12 19:54)

- **No queda error fuerte en el camino de la plata.** Deals, LTV y variantes están cerrados y testeados.
- **Riesgos reales (no decorativos):**
  1. Claims live puede no ejecutarse si `creative{body,title}` viene vacío (`object_story_spec`) o el fetch falla en silencio.
  2. El extractor de comentarios de Meta funciona con `--ad-url` a un post público, no con los permalinks de Ad Library de `--ads-json`. El test prueba parsers, no la adquisición real.
- **Edge de negocio:** idempotencia sin ventana temporal. Un segundo POST después de `GANADO` devuelve el mismo deal (probado: deal 11, GANADO, $1.000) en vez de crear uno nuevo. Fix: dedupe solo por `session_id` o ventana 24–48 h.
- **Hardening:** concurrencia, `object_story_spec`, consentimiento de cookies, teléfono `00`/0 de tronco, persistir `copy_variant_count`.
- **Decorativo/pulido:** más formularios UI, validar esquema del LLM, `MANTENER`→`REDUCIR`, `_fbp` sintético (no reemplaza al pixel).

Si hay que elegir tres: claims live con `object_story_spec` + warning; ventana de idempotencia; smoke real de `objection_miner --ad-url`. El resto puede esperar.

## Actualización v3 (commit 924e3e0 — cierre)

**6/6 comandos pasan.** El E2E de Playwright pasa con acceso completo; en sandbox restringido no puede abrir pipes
(no es un bug del código).

Cerrado:
- **Claims live:** `_extract_meta_creative_copy` cubre `object_story_spec` (link/video/photo/child_attachments) y
  `asset_feed_spec`; warning si falla el fetch; `claims_audit_status=no_copy` cuando no hay copy; `REDUCIR` por
  overshoot >1,5× tope. Test `test_judge.py` pasa.
- **Idempotencia concurrente:** `BEGIN IMMEDIATE` + WAL + `busy_timeout=15s`; ventana 48 h; excluye `GANADO`/`PERDIDO`;
  captura `IntegrityError`. Test 14/14: 6 POST concurrentes → 1 deal, 0 errores; post-GANADO → nueva oportunidad.
- **Consentimiento de cookies:** barra + `requireCookieConsent`; `_fbp`/`_fbc` solo tras aceptar. Test `test_quiz.mjs`.
- **E2E Meta comments:** fixture HTTP local (DOM + GraphQL + login wall) con Playwright; pasa.
- **Teléfono** `00`/0 de tronco, **esquema del LLM**, **copy fields en snapshots**: resueltos y testeados.

Riesgos residuales (no decorativos):
1. **CAPI sin gate de consentimiento:** al rechazar cookies, el servidor igual deriva `fbc` desde `fbclid` y dispara
   `QualifiedLead`. Para UE/España, mandar `consent` al servidor y gatear CAPI (u omitir `fbc`/`fbclid`).
2. **Validación contra Meta real:** el E2E prueba el código, no facebook.com. Falta un smoke de 10 min con un post
   público; si no, usar `--input-txt`. Además, el test debería marcar `[SKIP]` si no hay Chromium, no fallar el comando.

Decorativo: más UI/KPIs/dashboards, más campos persistidos, `_fbp` sintético “mejor formateado”, más reglas de Juez
sin datos. No cambia caja, lead ni decisión.

**Veredicto:** no queda error fuerte; el sistema está listo para el piloto. Lo que sigue es una decisión de
cumplimiento (CAPI + consentimiento) y una validación de campo (comentarios Meta reales).
