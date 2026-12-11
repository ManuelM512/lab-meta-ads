---
name: meta-judge
description: Audita diariamente campañas de Meta Ads combinando reglas matemáticas de CPA/apagado/escalado (Benjamín Cordero), matriz 2x2 de Hook Rate vs Hold Rate y memoria persistente en JSONL, generando un parte matutino en HTML Monograph.
---

# Skill: Meta Judge (`meta-judge` — El Juez v2)

## Propósito y fundamentos
Automatiza la auditoría diaria de anuncios en Meta Ads para tomar decisiones sin sesgo emocional y conservar memoria histórica de qué ganchos/ángulos funcionaron o se quemaron.

Combina tres fuentes del repositorio:
1. **Reglas del "Juez" (Benjamín Cordero):** apagado automático por gasto sin ventas o CPA por encima del máximo permitido, escalado solo con compras consistentes por debajo del CPA objetivo, y período de gracia para anuncios nuevos (`ESPERAR_DATOS`).
2. **Matriz 2×2 Hook Rate vs. Hold Rate (Dossier 05):**
   - `Hook Rate = (video_3s_plays / impressions) * 100` (umbral por defecto: `25%`).
   - `Hold Rate = (thruplays / video_3s_plays) * 100` (umbral por defecto: `15%`).
   - Permite distinguir si un anuncio que no vende falla en los primeros 3 segundos (`ITERAR_HOOK`), en el cuerpo (`ITERAR_CUERPO`), o en la landing/oferta (`REVISAR_LANDING`).
3. **Arquitectura híbrida Meta Ads MCP + Graph API + Memoria persistente:**
   - Para consultas ad-hoc dentro de Claude, usar el servidor oficial `mcp.facebook.com/ads`.
   - Para corridas diarias reproducibles (cron / GitHub Actions / CLI local), ejecutar `scripts/judge.py`, que registra cada veredicto en `memory/judge-learnings.jsonl` y genera un parte matutino visual en `reportes/juez-diario-YYYY-MM-DD.html`.

---

## Reglas de decisión

| Condición | Veredicto | Acción recomendada |
|---|---|---|
| `spend < min_spend_eval` y `purchases == 0` | `ESPERAR_DATOS` | No tocar. Dejar correr hasta alcanzar volumen mínimo estadístico. |
| `purchases == 0` y `spend >= max_spend_no_sale` | `APAGAR` | Pausar anuncio inmediatamente. Registrar por qué falló en memoria. |
| `purchases > 0` y `cpa > max_cpa` | `APAGAR` | CPA por encima del tope rentable. Pausar o cortar presupuesto. |
| `purchases >= scale_min_purchases` y `cpa <= scale_max_cpa` | `ESCALAR` | Duplicar o subir presupuesto +20%/+30% y producir 3 variaciones del mismo ángulo. |
| Gasto intermedio sin compras o CPA en zona gris + `Hook < 25%` y `Hold >= 15%` | `ITERAR_HOOK` | El cuerpo retiene bien; mantener desarrollo y regrabar solo los primeros 3 segundos. |
| Gasto intermedio sin compras o CPA en zona gris + `Hook >= 25%` y `Hold < 15%` | `ITERAR_CUERPO` | El gancho atrae clics/atención pero cae rápido; acortar intro y mostrar demo antes del segundo 8. |
| Gasto intermedio sin compras o CPA en zona gris + `Hook >= 25%` y `Hold >= 15%` | `REVISAR_LANDING` | El video engancha y retiene; el cuello de botella está en la landing, el quiz o el precio. |
| Resto de los casos con rendimiento estable | `MANTENER` | Seguir monitoreando sin cambios bruscos. |

---

## Uso rápido

### 1. Prueba offline con dataset de ejemplo (sin credenciales de Meta)
```powershell
python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --dry-run
```

### 2. Auditoría en vivo contra Meta Marketing API (solo lectura por defecto)
Configurar variables de entorno:
```powershell
$env:META_ACCESS_TOKEN = "EAAB..."
$env:META_AD_ACCOUNT_ID = "act_1234567890"
python skills/meta-judge/scripts/judge.py --live --date-preset last_7d --max-cpa 80 --max-spend-no-sale 80
```

### Parámetros principales
- `--input <ruta>`: archivo JSON con métricas de anuncios (para pruebas o exports).
- `--live`: consulta la Graph API v21.0 (`/{ad_account_id}/insights?level=ad`).
- `--date-preset`: ventana temporal en modo `--live` (`yesterday`, `last_3d`, `last_7d`, `last_14d`, `last_30d`). Default: `last_7d`.
- `--max-spend-no-sale`: gasto máximo tolerado con 0 compras antes de emitir `APAGAR`. Default: `120.0`.
- `--max-cpa`: CPA máximo rentable. Default: `120.0`.
- `--scale-max-cpa`: CPA máximo para recomendar `ESCALAR`. Default: `75%` de `--max-cpa`.
- `--scale-min-purchases`: compras mínimas para recomendar `ESCALAR`. Default: `2`.
- `--min-spend-eval`: gasto mínimo antes de emitir veredicto sobre un anuncio sin compras. Default: `30.0`.
- `--hook-threshold`: umbral mínimo de Hook Rate (%). Default: `25.0`.
- `--hold-threshold`: umbral mínimo de Hold Rate (%). Default: `15.0`.
- `--memory-file`: archivo JSONL de memoria acumulada. Default: `memory/judge-learnings.jsonl`.
- `--no-memory-write`: evita escribir en el JSONL (útil en tests repetidos si no se quiere duplicar historial).
- `--dry-run`: explícitamente garantiza modo auditoría sin mutaciones en Meta (por seguridad, el script es siempre solo-lectura salvo que se integre manualmente una acción de pausa).

---

## Salidas generadas
1. **Tabla en terminal** con KPIs, Hook/Hold Rate, cuadrante creativo y veredicto por anuncio.
2. **Memoria persistente** en `memory/judge-learnings.jsonl` (un registro JSON por anuncio decisivo).
3. **Reporte matutino visual (Monograph HTML)** en `reportes/juez-diario-YYYY-MM-DD.html`, enlazando `theme.css`.
