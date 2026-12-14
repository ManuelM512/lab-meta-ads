# Roadmap: de espía de anuncios a fábrica de productos validados (base interna)

> Entregable humano: `reportes/roadmap-producto-validacion-2026-12-13.html` (Dossier 10, Monograph, local).
> Este archivo es la versión comprimida. No mostrar crudo al usuario.

## Tesis

El repo es hoy un **sistema de inteligencia de anuncios**, no un **sistema de validación de productos**.
Sabe espiar y desarmar creativos; no sabe convertir esa evidencia en una tesis de producto y en una validación
con fecha de vencimiento. La mejora no es más scraping: son dos bucles.

- **Motor A — Product Intelligence:** anuncio → tesis de producto (evidencia, cuña, oferta, build, memo).
- **Motor B — Validation Factory:** idea → brief, anuncios, quiz/landing, preventa y decisión en 48 h.
- **Glue:** `intel.db` + `hook_library` + `offer_library` + `opportunity_memo` + `validation_scorecard`.

## Motor A (8 builds)

1. `intel.db` único: `competitors`, `products`, `offers`, `creatives`, `landings`, `pains`, `objections`, `hypotheses`, `experiments`. Migrar JSON actuales.
2. `funnel_spy.py`: landing, precio, garantía, bonus, urgencia, checkout, order bump, OTO; snapshot y diff.
3. Review mining 1–3★ (G2/Capterra/App Store/Chrome/Shopify/Amazon) + scoring de dolor/pago.
4. Build feasibility + moat score (API/MCP/formato, tiempo a MVP, regulación, integración, comunidad).
5. `opportunity_memo.py`: una página con tesis, evidencia, cuña, oferta, build, GTM, economía, riesgos, kill criteria.
6. Monitoreo competitivo con diff/alertas (nuevo creativo, precio, landing, geo).
7. Cross-platform: TikTok Creative Center + Google Ads Transparency → LinkedIn/YouTube.
8. Checklist legal/IP: recrear el trabajo, no el código/assets/copy/testimonios; marcas y claims.

## Motor B (8 builds)

1. `idea_to_brief.py`: avatar, enemigo, promesa, mecanismo, prueba, oferta, garantía, precio, CTA, objeciones.
2. Generador de hooks/ángulos desde `hook_library` (performance por vertical/formato).
3. Creative factory: templates de demo fea, UGC, antes/después, comparativa; 20/semana 70/20/10.
4. Generador de `quiz.config.json` + landing + stack de oferta (tripwire, bump, OTO).
5. Preventa/waitlist/depósito reembolsable con cupo, fecha y devolución.
6. Email/WhatsApp: 5–7 emails + 3 toques; el dinero está después del lead.
7. `validation_scorecard` + criterios de muerte pre-registrados; una variable por iteración.
8. Portfolio allocator/bandit + holdout/geo-test (incrementalidad).

## Prioridad

**P0:** `intel.db`; `funnel_spy.py`; `opportunity_memo.py`; `idea_to_campaign.py`; `validation_scorecard`.
**P1:** email/WhatsApp; TikTok/Google; creative factory + hook library; portfolio allocator + holdout.
**P2:** refunds/LTV por cohorte; orgánico-first; comunidad/moat.

## Qué NO construir

Más dashboards, otro scraper antes del funnel, avatares IA antes de hooks/ofertas, DRM antes de 10 clientes,
más formularios antes de usar la UI una semana, más métricas que nadie mira.

## Playbook 48 h

- **Día 0:** hipótesis del `intel.db` + brief + criterio de muerte. Evidencia: 3+ competidores >60 días, objeción dominante, cuña.
- **Día 1:** 10 hooks, 5 anuncios, quiz/landing, 3 emails; 100–300 USD. Hook Rate >25–30%, CTR >1,2–1,5%.
- **Día 2:** finalización 20–30%, calificados, 5–10% depósito/waitlist, 2+ preventas. Iterar una variable.
- **Día 3–7:** follow-up, 5 entrevistas, decidir construir/iterar/matar. Sin señal de pago, no se construye.

## Monetización

- Infoproductos: gratis → tripwire $9–47 → core $97–297 → backend $500–5k.
- B2B: diagnóstico → auditoría $1,5–5k → implementación $3,5–12k → retainer $1–3k/mes.
- Micro-SaaS: trial → mensual $19–99 → anual → LTD primera cohorte.
- Definir antes: precio ancla al dolor, garantía condicional, bump/OTO, payback, refunds, LTV por cohorte.

## Métricas

Descubrimiento: competidores >60d, brecha de precio, rating <3,5, 3+ objeciones.
Validación: CTR, CPL, finalización quiz, calificados, depósito/venta, CPA vs LTV, payback.
Portafolio: caja neta, no ROAS de plataforma.

## Legal/ético

Sí: recrear el trabajo, estructura de hooks, competir por precio/foco/localización/integración, usar datos públicos.
No: copiar código/assets/copy/testimonios, marcas confusas, reseñas/escasez falsas, claims sin evidencia, datos sin consentimiento (incluido CAPI).

## Regla de oro

Si el competidor desapareciera mañana, ¿tu producto seguiría teniendo sentido? Si sí, recreás un trabajo.
Si no, es un clon sin foso y con riesgo legal.
