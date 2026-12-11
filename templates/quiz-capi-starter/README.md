# Build 05 — Motor de Quiz Funnels + Meta CAPI Selectivo

Basado en `notas/quiz-funnels-y-vsl.md`: **cero dependencias npm** (corre nativo en Node 20+/24), estética **Monograph (`theme.css`)** y disparo selectivo de **Meta Conversions API (`QualifiedLead`)** con hasheo SHA-256 y deduplicación por `event_id`.

## Cómo adaptarlo a cualquier industria en 5 minutos
Editá únicamente `quiz.config.json` (preguntas, pesos de horas ahorradas, `minQualificationScore` y links a tu Mini-VSL / Stripe / Cal.com).

## Cómo probarlo
```powershell
cd templates/quiz-capi-starter
node test_quiz.mjs

# Levantar en navegador local (DRY_RUN=true por defecto):
node server.mjs
# Abrir http://127.0.0.1:3456
```
