# Economía, Pricing de Skills/MCPs, Costos, SOM y Proyecciones (Base de Conocimiento)

> **Versión visual con simulador interactivo:** abrir [`reportes/economia-pricing-y-proyecciones.html`](../reportes/economia-pricing-y-proyecciones.html) en el navegador.

## Benchmarks de Pricing (2025–2026)
- **Tier 1 (Indie/Dev en marketplaces como dotMCP / MCP Marketplace):** $19–$29/mes (comisión ~20% de plataforma).
- **Tier 2 (Vertical B2B sobre software de escritorio):** $39–$99/mes (o $390–$990/año), anclado contra plugins de $300–$2.995.
- **Tier 3 (Setup Productizado B2B):** $1.000–$4.000 setup + $150–$500/mes mantenimiento.

## Costos Reales (Unit Economics)
- **Anthropic Claude API (2026 con Prompt Caching):** Haiku 5.5 ($0.10/$0.50 MTok), Sonnet 5.5 ($2/$10 MTok, cache reads 0.05x–0.1x), Opus 5.5 ($4/$20 MTok). Estimado: **$0.80–$3.00/cliente/mes** (margen bruto 85%–95%).
- **Hosting MCP Remoto:** Cloudflare Workers ($0–$5/mes base TS/JS) o Railway ($5–$25/mes Python FastMCP).
- **Pasarela:** Stripe/LemonSqueezy (~4%–5%).
- **Meta Ads:** $300–$600/mes test inicial; escalar manteniendo Golden Ratio `LTV / CPA ≥ 3x`.
- **Regla crítica:** siempre poner cuotas/rate-limiting por cuenta para evitar loops agénticos que quemen el margen.

## TAM / SAM / SOM (Año 1)
- Contabilidad: ~110k firmas USA, ~65k–70k despachos España, cientos de miles LATAM → SOM realista 80–150 estudios ($4.7k–$8.8k MRR a $59/mes).
- InDesign/Catálogos: decenas de miles de imprentas/mayoristas → SOM realista 60–120 clientes ($2.9k–$5.9k MRR a $49/mes).
- AutoCAD/Revit: ~25k firmas USA, ~50k arquitectos España, miles LATAM → modelo híbrido 2 setups/mes + 30 licencias (~$6k/mes).
- Agro: ~30k agrónomos España, ~35k USA, altísima densidad Cono Sur → SOM 30–80 asesores ($2k–$5.5k MRR equivalente, estacional).
