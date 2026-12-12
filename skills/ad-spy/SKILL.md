---
name: ad-spy
description: Discover what products, tools, infoproducts, and services already exist and advertise for a given problem or industry (landscape discovery), then spy on their active paid ads (Meta Ad Library, LinkedIn Ad Library, Google Ads Transparency, YouTube) to infer profitability, dissect hooks/offers/funnels, detect market gaps (price, format, or USA/EN to ES/LATAM geographic arbitrage), score opportunities (0-25), and generate a visual Monograph HTML dossier in ./reportes/.
---

# Ad Spy — Mapa de Productos Existentes, Espionaje de Anuncios y Arbitraje

Esta skill cubre **dos capas complementarias** a partir de un problema, industria o nicho (incluso cuando todavía **no conocés ningún competidor**):
1. **Capa 1 — Descubrimiento de Productos por Problema/Área:** qué productos, herramientas, infoproductos y servicios ya existen y se publicitan hoy para resolver ese problema (sin depender solo del idioma).
2. **Capa 2 — Forense de Anuncios y Arbitraje de Mercados:** cuáles de esas soluciones parecen estar haciendo dinero real en tráfico pago, qué hooks/embudos usan, dónde hay brechas de **precio/formato/UX** y dónde hay **arbitraje geográfico** (ej. funciona en EE.UU./EN y no existe en ES/LATAM).

---

## Cómo funciona por detrás (qué hace el agente al ejecutar esta skill)
- **Scraper real incluido en el repo (`skills/ad-spy/scripts/spy_meta.py`):** usa **Playwright** para abrir Meta Ad Library pública, intercepta los payloads SSR y **GraphQL** en vivo (sorteando el bloqueo de `ads_archive` fuera de UE/UK), calcula días activos (`days_active`) y variaciones (`collation_count`), extrae links directos a landing y video `.mp4`, descarga previews locales y genera automáticamente:
  1. `ad-spy-data/<slug>/ads.json` (JSON estructurado para que Claude analice hooks, ángulos y ofertas).
  2. `reportes/spy-<slug>.html` (galería visual Monograph usando `theme.css`).
- **Comandos listos para ejecutar (requiere red; fuera del sandbox si aplica):**
  ```powershell
  # Buscar por marca o problema en todos los países y filtrar ganadores (>=30 días)
  python skills/ad-spy/scripts/spy_meta.py --query "DocuClipper" --country ALL --min-days 30 --max-ads 25

  # Espiar en España (UE) filtrando un anunciante puntual y bajando los .mp4 para teardown
  python skills/ad-spy/scripts/spy_meta.py --query "Holded" --advertiser "Holded" --country ES --min-days 60 --download-videos
  ```
- **Complemento:** búsqueda web en vivo, directorios públicos (G2, AppStores, Hotmart, Gumroad, Product Hunt), videos directos de YouTube (`watch?v=`) y links directos a LinkedIn Ad Library y Google Ads Transparency.

---

## Paso 1 — Capa 1: Descubrimiento de Productos para el Problema / Área

Antes de comparar idiomas o marcas conocidas, mapear **todo lo que el mercado ya ofrece** para ese dolor, buscando por **problema y tarea** (no solo por marca):

### 4 categorías obligatorias a mapear
1. **Software / SaaS / ERPs establecidos:** los incumbentes grandes o plataformas completas del rubro.
2. **Micro-apps, Plugins, Extensiones y MCPs:** soluciones puntuales que atacan una sola tarea dentro de un software o flujo.
3. **Infoproductos, Plantillas y Comunidades:** cursos, guías, packs de templates o comunidades pagas (Hotmart, Gumroad, Skool, Whop).
4. **Servicios Productizados / Agencias / Consultoras:** quién cobra por resolver ese mismo problema *Done-For-You*.

### Qué extraer de cada producto encontrado
- Qué problema exacto promete resolver y para qué perfil.
- Modelo de monetización y precio (pago único, suscripción, créditos, enterprise).
- Canal principal de adquisición (Meta Ads, LinkedIn Ads, Google Search/YouTube, orgánico/partners).
- **Tipo de hueco que deja abierto:**
  - *Hueco de precio* (ej. solo existe gratis roto o enterprise de $1.000+).
  - *Hueco de formato* (ej. venden cursos largos cuando el usuario quiere un botón/skill que lo haga solo).
  - *Hueco técnico/privacidad* (ej. solo cloud cuando el rubro exige local-first o normativa local).
  - *Hueco geográfico* (ej. validado en USA/EN, ausente en ES/LATAM).

---

## Paso 2 — Capa 2: Las 5 Señales Forenses (Cómo inferir si un anuncio hace dinero)

Sobre los productos y anunciantes descubiertos en el Paso 1, aplicar **5 señales verificables**:

1. **Longevidad (`Started running on`):**
   - `< 14 días`: test reciente (no concluyente).
   - `30 – 60 días`: ganador temprano (superó el filtro de apagado).
   - `60 – 180+ días`: *control* rentable (nadie quema plata 3+ meses seguidos).
   - *Regla de descarte:* ignorar anuncios viejos con etiqueta **`Low impression count`** (<100 impresiones = test abandonado).
2. **Densidad y velocidad de variaciones:**
   - **5 a 30+ variaciones activas** del mismo ángulo/oferta (distintos hooks de 3s, estáticos + reels + Looms) = escalado activo de presupuesto.
3. **Proxy de Gasto vía Transparencia UE / DSA (Fórmulas exactas):**
   Por la *Digital Services Act (DSA)*, Meta, LinkedIn y Google publican métricas de entrega en la Unión Europea y UK aunque la empresa sea de EE.UU.:
   - **Meta Ad Library (país `ES`, `DE`, `FR`, `GB`):** expone **EU Reach** (cuentas únicas) + edad/género + 1 año de archivo incluso de anuncios apagados.
     ```text
     Impresiones Estimadas = EU_Reach × Frecuencia (1.4 – 2.0 en B2B)
     Gasto Estimado (USD)  = (Impresiones Estimadas / 1000) × CPM_Meta_B2B ($20 – $50)
     ```
   - **LinkedIn Ad Library (clave en B2B):** expone **rango de impresiones UE** + porcentaje por país.
     ```text
     Gasto Estimado (USD)  = ((Min_Impresiones + Max_Impresiones) / 2 / 1000) × CPM_LinkedIn_B2B ($60 – $120)
     ```
   - **Google Ads Transparency Center:** variantes Search, YouTube y Display + fechas + impresiones UE.
4. **Coherencia económica del Funnel (`LTV / CPA`):**
   Hacer clic en el CTA y mapear el **Funnel Teardown completo** (Free Trial + créditos, preview gratis antes del paywall, Quiz, Mini-VSL, Demo, Tripwire + Order Bump + OTO).
5. **Arbitraje de Mercado (Geográfico y de Segmento):**
   - *Geográfico:* comparar volumen y sofisticación en **EE.UU./EN** frente a **España/LATAM (MX, AR, CO, CL, UY)**.
   - *De segmento:* detectar si todo lo que se publicita apunta a **Enterprise** dejando desatendido al profesional independiente / PyME.

---

## Paso 3 — Herramientas y Cómo Obtener la Información

### Nivel 1 — Directo y Gratuito ($0 · URL Builders)
- **Meta Ad Library (Global por problema/keyword o marca):**
  `https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL&q=<QUERY>&search_type=keyword_unordered`
- **Meta Ad Library (Filtro UE/DSA para EU Reach y demografía):**
  Cambiar `country=ALL` por `country=ES`, `country=GB` o `country=DE`.
- **LinkedIn Ad Library (B2B):**
  `https://www.linkedin.com/ad-library/search?keyword=<QUERY>`
- **Google Ads Transparency Center (Search + YouTube + Display):**
  `https://adstransparency.google.com/?text=<MARCA_O_DOMINIO>`
- **Descubrimiento de productos/infoproductos:** G2, Capterra, Product Hunt, Hotmart (Más Calientes), Gumroad, Skool/Whop, tiendas de plugins (Autodesk, Adobe, AppSource, Shopify, Chrome Web Store).
- **Videos reales en YouTube:** buscar URLs directas verificadas (`https://www.youtube.com/watch?v=<ID>`, nunca links a búsquedas) y usar `skills/youtube-transcribe/SKILL.md` (`yt-transcribe "<URL>" --frames`) para analizar guiones y sacar capturas cuadro a cuadro de demos/anuncios.

### Nivel 2 — Extracción Automatizada y Teardown Multimodal de Video (Playwright/Crawl4AI + Apify + Whisper + Gemini)
> **Nota técnica:** NO usar la API oficial de Meta (`ads_archive`) para comerciales en EE.UU./LATAM porque devuelve vacío (solo cubre UE/UK y políticos). Tampoco gastar semanas manteniendo scrapers caseros contra X/Twitter (API Pro cuesta $5.000/m y tiene muros anti-bot fuertes); usar herramientas probadas:
- **MCPs Open-Source listos en GitHub:**
  - `RamsesAguirre777/facebook-ads-library-mcp` (Python + **`crawl4ai`** + Chromium headless; expone `search_ad_library` y `scrape_ad_library_url`).
  - `proxy-intell/facebook-ads-library-mcp` (conector rápido Meta Ad Library).
  - `attainmentlabs/meta-ads-mcp` y `aaronpdoherty/meta-ads-genius` (para auditar tu propia cuenta + learning phase / breakdown effect).
- **Pipeline de Video Ad Teardown (estándar 2025–2026):**
  1. **Apify / Crawl4AI** extrae anuncios activos `>= 30 días` + URL directa del video (`hd_src` / `sd_src`).
  2. Descarga local del `.mp4` + transcripción con **`faster-whisper`**.
  3. **Gemini Multimodal (Flash/Pro)** recibe video + transcript y devuelve JSON estructurado: `hook_duration_seconds`, `hook_type`, `visual_hook_description` (exactos primeros 3s), `audio_hook_transcript`, `core_angle_or_pain_point`, `framework_structure`, `cta_text`, `creative_swipe_notes`.
  4. **Claude Code** lee la carpeta de JSONs y genera briefs y guiones nuevos para tu Laboratorio / Lego System.

### Diagnóstico Post-Lanzamiento (Matriz 2×2: Hook Rate vs. Hold Rate)
Al replicar anuncios ganadores espiados en tu Laboratorio, configurar estas dos métricas custom en Meta Ads Manager:
- **Hook Rate (Thumb-Stop):** `(3-Second Video Plays / Impressions) × 100` — objetivo **> 30%–40%**.
- **Hold Rate (Retención):** `(ThruPlays / 3-Second Video Plays) × 100` — objetivo **> 20%–35%**.
- **Reglas de iteración:**
  - *Hook Bajo + Hold Alto:* el cuerpo funciona pero nadie frena el scroll → **cambiá solo los primeros 3 segundos** (NO toques el cuerpo).
  - *Hook Alto + Hold Bajo:* clickbait o ritmo lento → recortá aire muerto y mostrá la demo antes.
  - *Hook Alto + Hold Alto:* ganador certificado → escalá y generá 3 hooks nuevos sobre ese cuerpo.

### Nivel 3 — Herramientas Pro (si escalan presupuesto)
- **Foreplay** (swipe files permanentes), **Atria AI** (Meta+TikTok con etiquetado IA y MCP), **AdSpy** (búsqueda en comentarios).

---

## Paso 4 — Matriz de Búsquedas por Problema y Categoría

Ejecutar siempre buscando **por problema/dolor** (para descubrir productos desconocidos) y **en dos idiomas** (EN + ES):

| Tipo de búsqueda | Keywords EN (USA / UK / Global) | Keywords ES (España / LATAM) |
| :--- | :--- | :--- |
| **Por problema puro (descubrimiento)** | `"stop manually <TAREA>"`, `"automate <TAREA>"`, `"<TAREA> in seconds"`, `"tool for <ROL>"`, `"best software for <TAREA>"` | `"automatizar <TAREA>"`, `"sin hacerlo manual"`, `"herramienta para <ROL>"`, `"ahorra horas <TAREA>"` |
| **Plugin / Software de escritorio** | `"alternative to <SOFTWARE>"`, `"plugin for <SOFTWARE>"`, `"<SOFTWARE> AI"` | `"plugin <SOFTWARE>"`, `"plantillas <SOFTWARE>"`, `"<SOFTWARE> con IA"` |
| **Micro-SaaS / Utilidad** | `"PDF to Excel"`, `"free trial"`, `"no credit card"`, `"AI teammate"` | `"convertir PDF a Excel"`, `"prueba gratis"`, `"conciliación automática"` |
| **Infoproducto / Servicio B2B** | `"exact system"`, `"toolkit"`, `"templates"`, `"AI audit"`, `"ROI calculator"` | `"sistema exacto"`, `"plantillas"`, `"taller gratuito"`, `"diagnóstico gratis"` |

---

## Paso 5 — Rúbrica de Calificación ("Product & Arbitrage Score" 0–25)

Puntuar cada oportunidad de 1 a 5 en 5 criterios:

| Criterio | 1 (Débil) | 3 (Medio) | 5 (Excelente) |
| :--- | :--- | :--- | :--- |
| **1. Validación de mercado (productos existentes)** | Nadie vende ni pauta nada | Existen algunos productos orgánicos | Varios productos pagos activos y pautando |
| **2. Tracción en ads (longevidad + gasto UE/DSA)** | 0–2 ads nuevos (<14d) | 5–15 ads, algunos >30d | 20+ ads activos, varios >60–90d / alto reach |
| **3. Calidad y replicabilidad del funnel** | Oferta confusa sin CTA | Trial/demo estándar | Oferta afilada (Quiz/Mini-VSL/Preview→Paywall) |
| **4. Brecha de mercado (precio, formato o geo)** | Saturado en todo | Competencia genérica cara | Fuerte en USA/Enterprise y vacío en ES/PyME |
| **5. Ventaja diferencial propia** | Difícil diferenciarse | Mejor UX o precio | 10× más barato / local-first / Puente+Cerebro MCP |

---

## Paso 6 — Entregables Obligatorios (Regla Monograph del Repo)

1. **Dossier visual en HTML usando `reportes/theme.css` (OBLIGATORIO):**
   Guardar en `reportes/ad-spy-<slug>.html` siguiendo la estética **Stripe Press / FT Monograph** (`#FFFBF5`, serif + monospace tabular, secciones `01..05`, **cero emojis decorativos**). Debe incluir:
   - **Mapa completo de productos existentes** para el problema/área (SaaS, plugins/micro-apps, infoproductos y servicios) + brechas de precio/formato detectadas.
   - **Auditoría forense de anuncios** (hooks, ofertas, precios, señales de gasto UE/DSA, links directos 1-clic a Meta/LinkedIn/Google Ad Library y videos directos verificados `youtube.com/watch?v=`).
   - **Análisis de arbitraje** (USA/EN vs. ES/LATAM y Enterprise vs. PyME) con Score 0–25 y plan táctico de réplica/diferenciación.
2. **Enlazar el dossier** en `reportes/index.html` y `README.md`.
3. **Resumen estructurado para agentes** en `notas/ad-spy-<slug>.md`.

---

## Automatización CLI incluida (Builds 01, 02 y 02b)
1. **Build 01 — Captura automática de Meta Ad Library (`scripts/spy_meta.py`):**
```powershell
# Unit tests (creative/copy fingerprints, variant counting, EU data_quality, SQLite snapshots)
cd skills/ad-spy/scripts; python test_ad_spy.py

# Captura en vivo con deduplicación, snapshots SQLite (ad_snapshots.db) y detalle UE opcional
python skills/ad-spy/scripts/spy_meta.py --query "Holded" --country ES --max-ads 15 --fetch-eu-reach
```
- Genera `creative_fingerprint` (duplicados exactos) y `copy_fingerprint` (`copy_variant_count` para contar variantes reales con distinto media).
- Marca explícitamente `data_quality` (`"ok"` con reach UE, `"missing"` en país UE sin dato, `"not_applicable"` fuera de UE) y guarda historial longitudinal en `ad-spy-data/ad_snapshots.db`.

2. **Build 02 — Video Ad Teardown v2 (`scripts/teardown_video.py`):**
```powershell
# Con suscripción local SIN API KEY (extrae scene cuts FFmpeg + audio features + OCR/taxonomía vía claude/agy CLI)
python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider auto

# Offline determinístico (FFmpeg keyframes + scene cuts + RMS/speech_ratio + Whisper VAD, sin OCR multimodal)
python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 2 --provider none --whisper-model tiny
```

3. **Build 02b — Objection Miner (`scripts/objection_miner.py`):**
```powershell
# Suite unitaria (Meta GraphQL parser, limpieza UI/copy, detección login/CAPTCHA, XSS guard, TXT loader)
cd skills/ad-spy/scripts; python test_objection_miner.py

# Desde permalink público de post de Meta/Facebook/Instagram (Playwright + GraphQL + DOM fallback; se detiene limpiamente ante login/CAPTCHA)
python skills/ad-spy/scripts/objection_miner.py --ad-url "https://www.facebook.com/<pagina>/posts/<id>" --provider auto

# Desde texto plano copiado manualmente (plan B si el post exige login), JSON local o Reddit vía Arctic Shift
python skills/ad-spy/scripts/objection_miner.py --input-txt comentarios.txt --provider auto
python skills/ad-spy/scripts/objection_miner.py --input-json skills/ad-spy/scripts/sample_comments.json --provider heuristic
python skills/ad-spy/scripts/objection_miner.py --subreddits fleetmanagement,AutoMechanics --query "software" --provider auto
```
