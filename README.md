# Meta Ads & AI Mini-Solutions Lab

Repositorio de investigación, reportes visuales, transcripciones y skills para descubrir dolores reales en industrias tradicionales, construir mini-soluciones defendibles con Claude y escalarlas con Meta Ads.

> **👉 Para leer todo con formato visual, abrí [`reportes/index.html`](reportes/index.html) en tu navegador.**

## Estructura del proyecto

- `reportes/` — **Entregables visuales en HTML (estética Monograph `theme.css`)**:
  - [`index.html`](reportes/index.html) — Hub visual interactivo con todo el conocimiento del proyecto.
  - [`deep-dive-3-industrias.html`](reportes/deep-dive-3-industrias.html) — Dossier 01: InDesign/Illustrator, Contabilidad/Excel y AutoCAD/Revit (citas, precios y videos directos).
  - [`deep-dive-agro.html`](reportes/deep-dive-agro.html) — Dossier 02: Agro & Agricultura de Precisión (QGIS, Ag Leader SMS, PDFs de suelo → prescripciones VRA, contexto UY/AR).
  - [`economia-pricing-y-proyecciones.html`](reportes/economia-pricing-y-proyecciones.html) — Dossier 03: Pricing MCP, costos API/infra, SOM por vertical y simulador interactivo a 12 meses.
  - [`ad-spy-4-industrias.html`](reportes/ad-spy-4-industrias.html) — Dossier 04: Espionaje de anuncios en las 4 industrias, fórmulas UE/DSA, calculadora de gasto estimado y arbitraje USA/EN → ES/LATAM.
- `skills/` — **Skills reutilizables** para Claude Code / Antigravity ([ver guía](skills/README.md)):
  - [`youtube-transcribe`](skills/youtube-transcribe/SKILL.md) — Transcribir videos de YouTube y extraer capturas.
  - [`pain-hunter`](skills/pain-hunter/SKILL.md) — Protocolo de 6 pasos para detectar y comprobar dolores vivos en cualquier industria.
  - [`ad-spy`](skills/ad-spy/SKILL.md) — Protocolo forense para espiar anuncios pagos, inferir rentabilidad (UE/DSA) y detectar arbitraje geográfico.
- `notas/` — Base de conocimiento en Markdown para los agentes.
- `transcripts/` — Transcripciones completas de videos de referencia.
- `CLAUDE.md` / `AGENTS.md` — Reglas del repo (incluye la regla de producir siempre salidas visuales en HTML para humanos con `reportes/theme.css`).

## Próximos Pasos (Roadmap)

- [ ] **Script real de scrapeo para `ad-spy` y `pain-hunter`** (`skills/ad-spy/scripts/` y `skills/pain-hunter/scripts/`):
  - Scraper con **Playwright / Apify** para Meta Ad Library que extraiga anuncios activos (`>30 días`), copy, fechas de inicio, EU Reach (DSA) y guarde capturas de pantalla automáticamente en los reportes.
  - Utilidad reutilizable en Python para resolver URLs directas verificadas de YouTube (`watch?v=`) y minar Reddit / Upwork / tiendas de plugins sin hacerlo manual.
- [ ] **Seleccionar 1 vertical prioritaria** (entre InDesign/Catálogos, Contabilidad/PDF Local-First, AutoCAD/Revit MEP o Agro) y diseñar el primer test de humo (**Quiz / Mini-VSL** + Laboratorio CBO en Meta Ads).
- [ ] **Plantilla base anti-copia:** armar el esqueleto reutilizable de **Puente Tonto Local + Cerebro MCP Remoto (HTTPS + OAuth/licencia Stripe)** para las primeras mini-soluciones vendibles.
- [ ] **Conectar Meta Ads MCP + System User Token** para montar el flujo de Laboratorio + El Juez.
