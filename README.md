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
  - [`playbooks-y-arquitectura-tecnica.html`](reportes/playbooks-y-arquitectura-tecnica.html) — Dossier 05: Playbooks reales 2025–2026 (video teardown multimodal, Hook/Hold Rate, 4 motores de Greg Isenberg, repos MCP open-source) y 6 implementaciones técnicas priorizadas.
- `skills/` — **Skills reutilizables** para Claude Code / Antigravity ([ver guía](skills/README.md)):
  - [`youtube-transcribe`](skills/youtube-transcribe/SKILL.md) — Transcribir videos de YouTube y extraer capturas.
  - [`pain-hunter`](skills/pain-hunter/SKILL.md) — Protocolo de 6 pasos (v3) para detectar y comprobar dolores vivos en cualquier industria.
  - [`ad-spy`](skills/ad-spy/SKILL.md) — Protocolo de 2 capas (v2): descubrimiento de productos por problema + forense de anuncios, Hook/Hold Rate y arbitraje.
- `notas/` — Base de conocimiento en Markdown para los agentes.
- `transcripts/` — Transcripciones completas de videos de referencia.
- `CLAUDE.md` / `AGENTS.md` — Reglas del repo (incluye la regla de producir siempre salidas visuales en HTML para humanos con `reportes/theme.css`).

## Próximos Pasos (Roadmap Técnico — ver detalle en Dossier 05)

- [x] **Build 01 — Meta Ad Library Scraper + Archiver (`skills/ad-spy/scripts/spy_meta.py`):** scraper real en Python + Playwright con intercepción GraphQL/SSR que baja anuncios activos (`--min-days`), variaciones, landings, URLs `.mp4`, previews locales y genera galería Monograph HTML (`reportes/spy-<slug>.html`) + JSON.
- [ ] **Build 02 — Video Ad Teardown Pipeline (`skills/ad-spy/scripts/teardown_video.py`):** `ffmpeg` + `faster-whisper` + Gemini Flash multimodal para desarmar hooks (0–3s visual/audio), ángulos y CTAs en JSON para Claude Code.
- [ ] **Build 03 — Pain Radar CLI (`skills/pain-hunter/scripts/radar.py`):** resolver URLs directas de YouTube (`watch?v=`) + filtrar hilos de Reddit ("pocos upvotes, muchos comentarios"), Upwork y extensiones abandonadas.
- [ ] **Build 04 — Remote MCP Server Template (`templates/remote-mcp-starter/`):** plantilla anti-copia (**Puente Tonto Local + Cerebro MCP Remoto** en Cloudflare Workers / Railway con OAuth 2.1 + cuotas Stripe).
- [ ] **Build 05 — Motor de Quiz Funnels & Calculadoras + CAPI (`templates/quiz-capi-nextjs/`):** Next.js + Meta Conversions API selectivo para validar la primera vertical ganadora.
- [ ] **Build 06 — Conexión Meta Ads MCP + El Juez v2:** conectar `mcp.facebook.com/ads` o `attainmentlabs/meta-ads-mcp` + System User Token con auditoría diaria de CPA, Hook Rate y Hold Rate.
