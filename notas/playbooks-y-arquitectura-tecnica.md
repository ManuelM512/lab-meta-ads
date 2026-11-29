# Playbooks Reales (2025–2026) e Implementaciones Técnicas (Base de Conocimiento)

> **Versión visual recomendada:** abrir [`reportes/playbooks-y-arquitectura-tecnica.html`](../reportes/playbooks-y-arquitectura-tecnica.html) en el navegador.

## 1. Playbooks de Ad Spy (2025–2026)
- **Pipeline Multimodal de Video Ads:** `Apify / Crawl4AI (Playwright)` extrae anuncios `>30d` + URL directa del `.mp4` (`hd_src`) → `faster-whisper` saca transcript con timestamps → **Gemini Multimodal** analiza video + audio devolviendo JSON (`hook_type`, `visual_hook_description` 0–3s, `core_angle`, `framework`, `cta_text`) → **Claude Code** genera nuevos briefs/guiones para el Lego System.
- **Matriz Diagnóstica 2×2 (Hook Rate vs. Hold Rate):**
  - `Hook Rate = (3s Plays / Impressions) × 100` (meta >30–40%)
  - `Hold Rate = (ThruPlays / 3s Plays) × 100` (meta >20–35%)
  - Bajo Hook + Alto Hold → cambiar solo los primeros 3s. Alto Hook + Bajo Hold → arreglar ritmo/cuerpo. Alto + Alto → escalar y sacar 3 hooks nuevos.
- **Repos GitHub reales:** `RamsesAguirre777/facebook-ads-library-mcp` (Python + `crawl4ai`), `proxy-intell/facebook-ads-library-mcp`, `attainmentlabs/meta-ads-mcp`, `aaronpdoherty/meta-ads-genius`, `talknerdytome-labs/claude-agents`.

## 2. Playbooks de Pain Mining (Greg Isenberg & Indie Hackers)
- **4 Motores:** (1) Reddit *pocos upvotes + muchos comentarios* + pre-venta en esos hilos; (2) Extensiones/plugins abandonados (1k–10k usuarios, ~3★); (3) G2/Capterra 2–3★ (*"What do you dislike?"*) + SEO `"alternative to [Competitor]"`; (4) Upwork trabajos manuales recurrentes + auditoría "Excel & Slack".
- **Advertencia técnica:** no gastar tiempo manteniendo scrapers caseros contra X/Twitter ($5k/m API Pro + muros anti-bot); usar Crawl4AI/Apify o DBs agregadas (BigIdeasDB/TrendGap).

## 3. 6 Builds Técnicos Priorizados para Manuel
1. `skills/ad-spy/scripts/spy_meta.py` (fork `crawl4ai`/Playwright o Apify — 1 día, $0–$10/m).
2. `skills/ad-spy/scripts/teardown_video.py` (`ffmpeg` + `faster-whisper` + Gemini Flash — 4–6 hs, ~$0.01/vid).
3. `skills/pain-hunter/scripts/radar.py` (resolver YouTube `watch?v=` + Reddit/Upwork/Stores — 1 día, $0).
4. `templates/remote-mcp-starter/` (Cloudflare Workers / Railway FastMCP + OAuth/Stripe anti-copia — 2 días, $0–$5/m).
5. `templates/quiz-capi-nextjs/` (motor de Quizzes/Calculadoras + Meta CAPI selectivo — 1 día, $0 Vercel).
6. Conexión Meta Ads MCP + El Juez v2 con Hook/Hold Rate + memoria (4 hs, $0).

## 4. Videos Directos Verificados
- Greg Isenberg Reddit + AI (21:20 · 546.8k): `https://www.youtube.com/watch?v=8vXoI7lUroQ`
- Greg Isenberg MicroSaaS (39:45 · 410.2k): `https://www.youtube.com/watch?v=ndqX4vbR7Rc`
- Starter Story $20K/mo Chrome Extension (13:13 · 314.1k): `https://www.youtube.com/watch?v=ty9ZcimL6VE`
- Apify Monitor Meta Ads (5:33): `https://www.youtube.com/watch?v=uQonVL356Ec`
- n8n + Apify Ad Spy (10:47): `https://www.youtube.com/watch?v=71kwdlJL-34`
- Hook Rate + Hold Rate (5:36): `https://www.youtube.com/watch?v=M01eyd-SGHI`
- Reverse-Engineered 500 Meta Ads (17:38): `https://www.youtube.com/watch?v=wUDjOp7UuKs`
- Add Meta Ads MCP to Claude (0:16): `https://www.youtube.com/watch?v=tRfbHIMhZPE`
