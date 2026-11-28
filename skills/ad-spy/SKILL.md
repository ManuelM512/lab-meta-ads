---
name: ad-spy
description: Spy on active paid ads (Meta Ad Library, LinkedIn Ad Library, Google Ads Transparency, YouTube) for a specific industry or competitor set to infer which ads are profitable, reverse-engineer offers/hooks/funnels, detect USA/EN to ES/LATAM geographic arbitrage gaps, score opportunities (0-25), and generate a visual Monograph HTML dossier in ./reportes/.
---

# Ad Spy — Inteligencia Competitiva de Anuncios y Arbitraje de Mercados

Esta skill estandariza cómo espiar anuncios pagos en cualquier industria, **inferir cuáles están generando dinero real**, detectar **brechas de arbitraje geográfico (USA/EN → España/LATAM)** y documentar evidencia accionable para armar tu oferta, tus creativos y tu embudo (Quiz / Mini-VSL).

---

## Cuándo usar esta skill
- Cuando ya detectaste un dolor vivo (con `skills/pain-hunter/SKILL.md`) y querés comprobar **cómo se publicitan hoy** las soluciones existentes o adyacentes en esa industria.
- Cuando querés detectar **productos/ángulos que ya escalan en EE.UU./Europa** y casi no tienen competencia pautando en español/LATAM.
- Antes de producir tu primera tanda de creativos para el Laboratorio de Meta Ads.

---

## Paso 1 — Las 5 Señales Forenses (Cómo inferir si un anuncio hace dinero)

Las plataformas no publican el ROAS ni la facturación del competidor. Se combinan **5 señales verificables**:

1. **Longevidad (`Started running on`):**
   - `< 14 días`: test reciente (no concluyente).
   - `30 – 60 días`: ganador temprano (superó el filtro de apagado).
   - `60 – 180+ días`: *control* rentable. Ningún anunciante racional mantiene pauta activa 3+ meses perdiendo dinero.
   - *Regla de descarte:* ignorar anuncios viejos que muestren la etiqueta **`Low impression count`** (<100 impresiones = test abandonado).
2. **Densidad y velocidad de variaciones:**
   - Si una marca corre **5 a 30+ variaciones activas** del mismo ángulo/oferta (distintos hooks de 3s, estáticos + reels + Looms, distintos países), está escalando presupuesto activamente.
   - Si tiene 1 solo anuncio estático hace 6 meses sin variaciones, suele ser pauta mínima de mantenimiento o remarketing.
3. **Proxy de Gasto vía Transparencia UE / DSA (Fórmulas exactas):**
   Por la *Digital Services Act (DSA)*, Meta, LinkedIn y Google publican métricas de entrega en la Unión Europea y UK aunque la empresa sea de EE.UU.:
   - **Meta Ad Library (filtro país UE: `ES`, `DE`, `FR`, `GB`):** expone **EU Reach** (cuentas únicas alcanzadas) + edad/género + archivo histórico de 1 año incluso de anuncios apagados.
     ```text
     Impresiones Estimadas = EU_Reach × Frecuencia (1.4 – 2.0 en B2B)
     Gasto Estimado (USD)  = (Impresiones Estimadas / 1000) × CPM_Meta_B2B ($20 – $50)
     ```
   - **LinkedIn Ad Library (imprescindible en B2B: CAD, Contabilidad, Agro, SaaS):** expone **rango de impresiones UE** + porcentaje por país.
     ```text
     Gasto Estimado (USD)  = ((Min_Impresiones + Max_Impresiones) / 2 / 1000) × CPM_LinkedIn_B2B ($60 – $120)
     ```
   - **Google Ads Transparency Center:** expone variantes activas en Search, YouTube y Display, fechas de primera/última aparición y rangos en UE.
4. **Coherencia económica del Funnel (`LTV / CPA`):**
   Hacer clic en el anuncio y mapear el **Funnel Teardown completo**:
   - *Tipo de entrada:* Free Trial + créditos gratis / Calculadora interactiva / Quiz / Mini-VSL / Demo agendada / Tripwire ($19–$49 + Order Bump + OTO).
   - *Ticket y recurrencia:* Si pagan LinkedIn/Meta hace 90 días para un SaaS de $49/mes o setup de $1.500, su LTV paga el CAC holgadamente.
5. **Brecha de Arbitraje Geográfico (USA/EN → ES/LATAM):**
   Comparar sistemáticamente el volumen de anuncios y sofisticación en **EE.UU./Inglés** frente a **España y LATAM (MX, AR, CO, CL, UY)**:
   - **Arbitraje ALTO (5/5):** 3+ competidores pautando fuerte en EE.UU./EN con ángulos modernos de IA/automatización, y **0–1 anunciantes en español** (o solo software viejo/enterprise lento).
   - **Arbitraje MEDIO (3/5):** Hay competidores locales en español, pero genéricos (ERPs completos) sin atacar el micro-dolor puntual ni con precios accesibles.
   - **Arbitraje BAJO (1/5):** Mercado hispano saturado de clones con el mismo ángulo y precio.

---

## Paso 2 — Herramientas y Cómo Obtener la Información

### Nivel 1 — Directo y Gratuito ($0 · URL Builders exactos)
Construir links clickeables directos en el reporte para auditar creativos, videos y capturas en vivo:

- **Meta Ad Library (Global por keyword/marca):**
  `https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL&q=<MARCA_O_KEYWORD>&search_type=keyword_unordered`
- **Meta Ad Library (Truco UE/DSA — España / UK / Alemania):**
  Cambiar `country=ALL` por `country=ES` o `country=GB` o `country=DE` para desbloquear *EU Reach*, demografía y anuncios apagados del último año.
- **LinkedIn Ad Library (B2B):**
  `https://www.linkedin.com/ad-library/search?keyword=<MARCA_O_KEYWORD>`
- **Google Ads Transparency Center (YouTube + Search + Display):**
  `https://adstransparency.google.com/?text=<MARCA_O_DOMINIO>`
- **Videos reales / Demos en YouTube:**
  Extraer URLs directas `https://www.youtube.com/watch?v=<ID>` (nunca links a búsquedas) y usar `skills/youtube-transcribe/SKILL.md` (`yt-transcribe "<URL>" --frame-at ...`) cuando haga falta analizar guiones o extraer capturas de pantalla.

### Nivel 2 — Extracción Automatizada (Agente IA / Playwright / Apify)
> **Nota técnica:** NO usar la API oficial de Meta (`ads_archive`) para comerciales en EE.UU./LATAM porque devuelve vacío (solo cubre UE/UK y políticos).
- **MCP Playwright local:** instalar `facebook-ads-library-mcp` o script Playwright propio para extraer copy, fechas, links de video/imagen y tomar capturas de anuncios antes de que el competidor los apague.
- **Apify Actors:** `automation-lab/facebook-ads-library` o `leadsbrary/meta-ads-library-scraper` → filtrar `days_active >= 30` → pasar por LLM con visión para generar tabla `Hook | Dolor | Oferta | Formato | Landing | CTA`.

### Nivel 3 — Herramientas Pro (si escalan presupuesto)
- **Foreplay:** guardar *swipe files* permanentes con extensión Chrome.
- **Atria AI:** base Meta + TikTok con etiquetado IA + MCP nativo.
- **AdSpy:** búsqueda dentro de comentarios de anuncios (*"precio"*, *"dónde compro"*).

---

## Paso 3 — Matriz de Búsquedas por Tipo de Industria

Ejecutar siempre en **dos idiomas** (EN en `US/GB` + ES en `ES/MX/AR/CO/CL/UY`):

| Tipo de objetivo | Keywords EN (USA / UK) | Keywords ES (España / LATAM) |
| :--- | :--- | :--- |
| **Plugin / Software de escritorio** | `"alternative to <SOFTWARE>"`, `"plugin for <SOFTWARE>"`, `"automate <SOFTWARE>"`, `"stop manually"` | `"automatizar <SOFTWARE>"`, `"plantillas <SOFTWARE>"`, `"sin hacerlo manual"`, `"ahorra horas"` |
| **Micro-SaaS / Utilidad IA** | `"PDF to Excel"`, `"AI teammate"`, `"in 30 seconds"`, `"no more manual"`, `"free trial"` | `"convertir PDF a Excel"`, `"conciliación automática"`, `"prueba gratis"`, `"catálogo automático"` |
| **B2B / Consultoría / Setup** | `"AI audit"`, `"for accounting firms"`, `"for architects"`, `"book a demo"`, `"ROI calculator"` | `"para estudios contables"`, `"para arquitectos"`, `"para agrónomos"`, `"diagnóstico gratis"` |
| **Infoproducto / Kit** | `"steal my"`, `"exact system"`, `"toolkit"`, `"templates"`, `"workshop"` | `"sistema exacto"`, `"plantillas"`, `"taller gratuito"`, `"kit completo"` |

---

## Paso 4 — Rúbrica de Calificación ("Winner & Arbitrage Score" 0–25)

Puntuar cada vertical/competidor auditado de 1 a 5 en 5 criterios:

| Criterio | 1 (Débil) | 3 (Medio) | 5 (Excelente) |
| :--- | :--- | :--- | :--- |
| **1. Longevidad y volumen** | 0–2 ads nuevos (<14d) | 5–15 ads, algunos >30d | 20+ ads activos, varios >60–90d |
| **2. Señal de gasto (UE/DSA & LinkedIn)** | Impresiones mínimas | Tráfico constante moderado | Reach/Impresiones altos y continuos |
| **3. Calidad del funnel/oferta** | Web genérica sin CTA claro | Trial/demo estándar | Oferta afilada (Quiz/Mini-VSL/Trial + créditos) |
| **4. Arbitraje USA/EN → ES/LATAM** | Saturado en español | Competencia genérica en ES | Fuerte en USA/EN y casi vacío en ES/LATAM |
| **5. Ventaja diferencial propia** | Difícil diferenciarse | Mejor UX o precio | 10x más barato / hiper-local / Puente+MCP |

---

## Paso 5 — Entregables Obligatorios (Regla Monograph del Repo)

1. **Dossier visual en HTML usando `reportes/theme.css` (OBLIGATORIO):**
   Guardar en `reportes/ad-spy-<slug>.html` siguiendo la estética **Stripe Press / FT Monograph** (papel `#FFFBF5`, serif + monospace tabular, secciones numeradas `01..05`, **cero emojis decorativos**). Debe incluir:
   - Resumen de señales forenses + fórmulas UE/DSA aplicadas.
   - Matriz comparativa **USA/EN vs. ES/LATAM (Arbitraje)** con Score 0–25.
   - Ficha por competidor/industria: **en qué se enfocan sus anuncios (hooks/ángulos), qué ofrecen, estimación de tracción/dinero, mercado al que apuntan, links directos 1-clic a Meta Ad Library + LinkedIn Ad Library + Google Transparency**, y **links directos a videos reales (`youtube.com/watch?v=...`)** o capturas locales si se extrajeron.
   - Plan táctico de réplica/arbitraje (qué copiar del ángulo ganador, qué mejorar y qué embudo Quiz/Mini-VSL lanzar).
2. **Enlazar el nuevo dossier** en `reportes/index.html` y `README.md`.
3. **Resumen estructurado para agentes** en `notas/ad-spy-<slug>.md`.
