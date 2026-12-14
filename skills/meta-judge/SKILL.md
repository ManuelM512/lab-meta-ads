---
name: meta-judge
description: Audita diariamente campañas de Meta Ads combinando estadística Bayesiana (Beta-Binomial + pérdida esperada + IC 90%), guardrails por oferta, validador de claims prohibidos, Matriz 2x2 Hook/Hold y memoria persistente JSONL.
---

# Skill: Meta Judge (`meta-judge` — El Juez v2 Bayesiano)

## Propósito y fundamentos
Automatiza la auditoría diaria de anuncios en Meta Ads sin sesgo emocional ni decisiones prematuras por muestra chica, conservando memoria histórica de aprendizajes.

Combina cuatro capas:
1. **Decisión estadística Bayesiana (Beta-Binomial):** calcula la probabilidad posterior `P(CPA > max_cpa_oferta)`, el **intervalo de credibilidad 90% (`IC90`)** y la **pérdida esperada por conversión** antes de recomendar escalar o apagar. Bloquea veredictos si `clicks < n_min` (`MUESTRA_INSUFICIENTE`).
2. **Guardrails por oferta (`--offers-json`):** `max_cpa = LTV * margen / 3` por oferta en lugar de un único umbral global.
3. **Compliance de copy (`--claims-file`):** valida tanto en modo offline como en `--live` (hidratando `creative{body,title,object_story_spec,asset_feed_spec}` desde Graph API) que ningún anuncio viole reglas prohibidas (`CLAIM_BLOQUEADO`). Si el fetch falla o un anuncio llega sin copy, emite advertencia explícita (`claims_audit_status="no_copy"`) en consola y HTML en vez de silenciar el error.
4. **Matriz 2×2 Hook Rate vs. Hold Rate + Memoria + Integración Command Center:** separa fallos de `0–3s` (`ITERAR_HOOK`), desarrollo (`ITERAR_CUERPO`) o embudo (`REVISAR_LANDING`), escribe en `memory/judge-learnings.jsonl`, sincroniza a Build 07 (`--push-command-center`) y redacta brief diario vía `claude` / `agy` CLI (`--ai-brief`).

---

## Reglas de decisión

| Condición | Veredicto | Acción recomendada |
|---|---|---|
| Copy/hook coincide con patrón prohibido de `--claims-file` | `CLAIM_BLOQUEADO` | Pausar y reescribir copy antes de publicar o escalar. |
| `spend < min_spend_eval` o (`clicks < n_min` y `spend < max_spend_no_sale`) | `ESPERAR_DATOS` / `MUESTRA_INSUFICIENTE` | No tocar hasta alcanzar muestra mínima estadística. |
| (`purchases == 0` y `spend >= max_spend_no_sale`) o `P(CPA > tope_oferta) >= 80%` | `APAGAR` | Pausar anuncio hoy y registrar fallo en memoria. |
| `purchases >= scale_min_purchases`, `cpa <= 0.75 * tope_oferta` y `P(escalable) >= 65%` | `ESCALAR` | Subir presupuesto +20% y producir 3 variaciones del gancho. |
| `purchases > 0` y `cpa > 1.5 * tope_oferta` (aún sin llegar a `P>tope >= 80%`) | `REDUCIR` | Recortar presupuesto 50% mientras se junta muestra y auditar ángulo/landing. |
| 0 compras en zona intermedia + `Hook < 25%` y `Hold >= 15%` | `ITERAR_HOOK` | Mantener cuerpo y regrabar solo los primeros 3 segundos. |
| 0 compras en zona intermedia + `Hook >= 25%` y `Hold < 15%` | `ITERAR_CUERPO` | Recortar desarrollo y mostrar demo/prueba antes del segundo 8. |
| 0 compras en zona intermedia + `Hook >= 25%` y `Hold >= 15%` | `REVISAR_LANDING` | El video retiene; auditar Quiz, fricción del email y oferta. |
| Zona intermedia con incertidumbre Bayesiana | `MANTENER` | Dejar correr 24–48h más para estrechar el IC 90%. |

---

## Uso rápido y verificación

```powershell
# 1. Suite unitaria (verifica Bayes, IC90, n_min, guardrail por oferta y CLAIM_BLOQUEADO)
cd skills/meta-judge/scripts; python test_judge.py

# 2. Corrida offline con compliance y brief CLI local (claude/agy sin API key)
python skills/meta-judge/scripts/judge.py --input skills/meta-judge/scripts/sample_ads.json --claims-file skills/meta-judge/scripts/sample_claims.json --dry-run --ai-brief

# 3. Auditoría en vivo contra Meta Marketing API (version en `META_GRAPH_API_VERSION`, default `v27.0`; solo lectura) + sync a Build 07
$env:META_ACCESS_TOKEN = "EAAB..."
$env:META_AD_ACCOUNT_ID = "act_1234567890"
python skills/meta-judge/scripts/judge.py --live --date-preset last_7d --claims-file skills/meta-judge/scripts/sample_claims.json --push-command-center http://127.0.0.1:8070
```

## Moneda, objetivo y memoria
- `--currency CODE`: por defecto toma la del JSON de entrada (o `account_currency` en `--live`); los montos se muestran con su código (USD conserva `$`).
- `--target-cpa X`: fija `max_cpa = X` y `max_spend_no_sale = 3X`, en la moneda de la cuenta. Si la moneda no es USD y falta, el script termina con exit 2.
- `--scale-min-purchases N` (default 10): compras mínimas para `ESCALAR`.
- La memoria reemplaza la entrada del mismo `(date, ad_id)` en vez de duplicarla.
- Los guardrails de `--offers-json` (`ltv_usd`, `max_cpa_usd`) se interpretan en la moneda de la cuenta.
