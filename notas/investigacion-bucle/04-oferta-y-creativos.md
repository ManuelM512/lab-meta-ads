# 04 - Oferta, página de venta y piezas de anuncio (ticket bajo con pauta en Meta)

Fecha: 2026-12-14. Metas: M5 (oferta y activos), parte de M7. Búsquedas genéricas; no se transcribió ningún video.

## 1. Lo que hay que saber

1. **Estructura típica de la oferta**: producto de entrada de 7 a 47 USD que busca cubrir el costo de adquisición, order bump en el checkout al 10-40 % del precio principal, upsell de un clic y a veces downsell. `[consenso]` (Pandavideo, Thrive Themes, Hotmart, HeroSpark, Art of Online Business). La recuperación del gasto se logra subiendo el ticket medio: un caso citado pasó de perder con CPA 50 / producto 60 a ganar con ticket medio 95 por bump más upsell. `[opinión]`, relato de podcast de vendedor de cursos.
2. **Tasas de aceptación**: bump 20-40 % es la cifra repetida por vendors (Systeme.io, Focus Digital 37,8 %); HeroSpark usa 25 % "conservador"; Hotmart dice que 1 de cada 5 compradores lo agrega. Upsell: 5-15 % con buena ejecución según blogs; Kajabi da 15-25 % como "bueno" y HeroSpark 12 %; un dato medido por vistas (Candy Rack, ecommerce) da mediana de 2,4 %. `[consenso]` en el orden de magnitud, todas autodeclaradas; no hay dataset independiente de 2025-2026.
3. **Un caso con números, 2026**: bundle de plantillas a 27 USD, bump 17 USD (aceptación ~50 %), upsell 77 USD (~7 %), downsell 47 USD, ticket medio ~55 USD, ROAS ~2,5x con video de cara a cámara; cuando pasó a B-roll con texto, el ticket medio cayó casi a la mitad y el ROAS a ~1,0x porque los compradores dejaron de tomar el bump. `[demostrado]` parcialmente (relato propio, gasto no divulgado). Fuente: Art of Online Business, 6-abr-2026. Lección: el creativo cambia el perfil del comprador, no solo el CTR.
4. **Conversión de referencia**: página de venta con tráfico frío 1-3 % (HeroSpark citando Unbounce, jul-2026, rango propio del guía); checkout ~30 % derivado del abandono de carrito de 70 % (Baymard, e-commerce general); CTR de anuncio Meta 1-2 % (LocalIQ). `[opinión]`: son referencias genéricas, no de infoproducto. Entre página y checkout, el caso anterior da 25-36 % de clic.
5. **Formato de anuncio**: no hallé datos independientes de estática vs video. Un vendor de herramienta (Hookd) sostiene que la imagen sirve para plantillas y ebooks si el valor se entiende en 2 segundos; el único caso con números favoreció video de cara a cámara. `[opinión]`.
6. **Diversidad sobre volumen**: tras Andromeda, varias agencias dicen que Meta trata anuncios casi idénticos como uno solo y reportan una columna "Creative Diversity" en Ads Manager; la cifra "20+ anuncios nuevos al mes dan 65 % más ROAS" no se pudo rastrear a su estudio. `[opinión]`.
7. **Políticas**: lo que más pega a infoproductos es "resultados poco realistas" / oportunidad económica, atributos personales, prácticas comerciales engañosas (precios engañosos, avales no autorizados) y "elusión de sistemas" (clonar cuentas, cloaking). Ver sección 5. `[demostrado]` en lo oficial; los motivos de suspensión vienen de blogs `[opinión]`.
8. **Ley**: el reembolso no es solo una garantía de marketing. Brasil da 7 días (CDC art. 49) a ventas a distancia, y las fuentes jurídicas lo aplican a cursos online; Argentina y Chile 10 días; Uruguay pasa a 10 días con botón de arrepentimiento (Ley 20.531, oct-2026). EE.UU.: la FTC multó en abril 2026 a Publishing.com por promesas de ingresos, garantía "sin preguntas" con condiciones ocultas y testimonios de empleados. `[demostrado]` (texto legal / comunicado FTC).

## 2. Cómo lo hacen en la práctica

1. Entrada a 7-47 USD (27 y 37 son los ejemplos repetidos); bump de 20-40 % del precio (Hotmart, HeroSpark) o 10-25 % (Thrive Themes), siempre complementario (calendario, plantillas extra, checklist).
2. Upsell de un clic a ~2-3 veces el precio de entrada (caso: 27 a 77); downsell para quien lo rechaza (47). Hotmart sugiere upsell 15-30 % sobre el valor original, lo que contradice al caso; no hay consenso.
3. Cálculo de CPA permitido: ticket medio menos costo de entrega menos margen. Ejemplo publicado: tope de CPA 30, precio 40, costo 10, margen 20 por cliente.
4. Página: para tráfico frío, las guías (Neil Patel, Thrive) piden promesa y subtítulo, imagen o video del producto, llamado a la acción arriba, prueba y confianza, explicación del contenido, oferta, garantía, preguntas frecuentes y repetir el CTA. Si el precio es bajo, hay desacuerdo entre larga y corta; se debe testear. No hallé una estructura sección por sección respaldada con datos.
5. Anuncio: texto principal de 50-150 caracteres (recomendación en el Ads Guide oficial), título de 27; lo importante en los primeros ~125 caracteres. La imagen debe mostrar el valor en 2 segundos.
6. Medición: bump y upsell se miden por separado (HeroSpark insiste en leer ROAS, CAC y ticket juntos).

## 3. Qué se puede automatizar y qué no

| Paso | Programa solo | Programa prepara, persona decide | Solo persona |
|---|---|---|---|
| Fijar precio de entrada, bump y upsell en moneda local | Calcular rangos con las reglas de abajo | Elegir precios finales | Decidir la oferta |
| Cálculo de CPA tope y punto de equilibrio | Sí | | |
| Imágenes estáticas (maqueta, lista de lo que incluye, texto sobre fondo, captura de plantilla) | Renderizar en 1440x1800, 1440x1440, 1440x2560 | Revisar legibilidad y promesas | Aprobar cada pieza |
| Textos de anuncio y página | Borrador en es/pt/en | Pasarlos por el linter | Aprobar promesas y garantía |
| Pasar el linter de políticas | Sí (palabras de ingreso, atributos, antes/después, urgencia) | | Casos grises |
| Subir anuncios | No (el alcance excluye crear campañas) | Guía de subida | Sí |
| Verificar zonas seguras | Sí, recortando la imagen según proporción | | Vista previa en Ads Manager |

## 4. Reglas y números para el software

- Si precio principal P, entonces bump entre 0,10P y 0,40P; descartar bump que no sea complementario. Confianza: media (vendors).
- Si aceptación de bump < 15 %, entonces marcar "oferta o precio débiles". Fuente: Systeme.io. Confianza: baja-media.
- Si aceptación de bump esperada, usar 20 % como supuesto conservador de planificación (Hotmart "1 de 5", HeroSpark 25 %) y 5-12 % para upsell. Confianza: media-baja; reemplazar con datos propios apenas existan.
- Si el creativo cambia y baja el ticket medio más de ~30 % con tráfico estable, entonces alertar: pasó en el caso de 2026 (caída ~50 %). Confianza: baja (un caso).
- Si cualquier texto de anuncio o página promete ingresos, cifras, plazos o resultados garantizados, entonces bloquear. Fuentes: Meta (unrealistic outcomes), FTC. Confianza: alta.
- Si el texto usa "tú/usted" pegado a una condición protegida (salud, finanzas vulnerables, edad, etc.), entonces bloquear. Fuente: política de atributos personales. Confianza: alta.
- Si hay temporizador, cupos o "últimas unidades", entonces exigir que sea real y que no se reinicie; en digital, evitar cupos. Fuente: informe de patrones oscuros de la FTC y la secundaria; Meta no lo dice con esas palabras en lo que pude leer. Confianza: media.
- Si hay testimonios, entonces exigir autoría real y relación comercial divulgada; prohibir testimonios inventados o de empleados sin aviso. Fuente: regla FTC sobre reseñas (vigente desde 21-oct-2024) y caso Publishing.com. Confianza: alta.
- Formatos: 4:5 a 1440x1800 para feed (mínimo 600x750, 30 MB, JPG/PNG, tolerancia 3 %, oficial); 9:16 a 1440x2560 para Stories y Reels y 1:1 para carrusel (esto último viene de terceros, las fuentes discrepan en 4:5 de carrusel). Confianza: alta para feed, media para el resto.
- Zonas seguras 9:16: ~250 px arriba y 250-340 px abajo sin texto crítico; con avisos legales dejar libre hasta el 40 % inferior. Terceros, discrepan; validar en vista previa. Confianza: media-baja.
- Moneda y precio local: reembolso y garantía deben figurar en página y checkout; no ocultar condiciones. Confianza: alta.
- Producto digital en Uruguay: mostrar enlace "Botón de arrepentimiento" visible y plazo de 10 días si la reforma está vigente (verificar). Confianza: media.

## 5. Riesgos

- **Meta, oficial**: política de atributos personales (prohíbe afirmar o insinuar que se conocen características protegidas; permite "tú" sin atributo). Política de "Prácticas comerciales inaceptables" (precios engañosos, avales no autorizados, retornos garantizados). Política de resultados poco realistas y oportunidad económica: no pude abrir la página (error 404 desde mi herramienta), solo vi su resumen en el buscador. Meta restringe ciertos reclamos en oportunidad económica, salud, y exige calificativos a testimonios con resultados. Antes y después: la fuente oficial que vi es la de salud/cosmética; no confirmé una regla general para infoproductos.
- **Cuenta**: blogs señalan "elusión de sistemas" (cloaking, abrir cuenta nueva tras una deshabilitada, escribir mal palabras para pasar revisión) como causa frecuente de cierre, y que la landing se revisa junto al anuncio. Fuentes de terceros, sin cifras. El plazo de apelación varía entre fuentes (180 días vs seis meses).
- **Legal EE.UU.**: promesas de ingresos sin sustento, garantía ilusoria y testimonios incentivados fueron cargos contra Publishing.com (propuesta de orden, 13-abr-2026, USD 1,5 millones; hasta USD 53.088 por violación futura). Cuenta regresiva falsa es práctica engañosa.
- **Legal Latam**: plazos de arrepentimiento y exención de digital distintos por país; si el vendedor no informa el derecho, el plazo se extiende (Chile hasta 90 días según una fuente secundaria; Uruguay: "en cualquier momento").
- **Error típico**: optimizar para el clic con B-roll y texto y bajar el ticket medio sin notarlo; calcular recuperación del gasto sin descontar reembolsos.

## 6. Lo que no encontré o no pude confirmar

- Tasas de bump y upsell independientes y recientes; todo es de vendors o relatos.
- Estructura de página sección por sección con datos de conversión; conversión de checkout específica de infoproductos.
- Rendimiento comparado de estática, carrusel y video; cuántas variantes por conjunto y cada cuánto se renuevan; no hay fuente confiable.
- Diferencias de largo de texto y tono entre inglés, español latino y portugués: nada hallado.
- El texto oficial de "resultados poco realistas" (404), los límites de texto dentro de la imagen y las zonas seguras oficiales (el Ads Guide no mostró la sección).
- Plazos y excepciones para contenido digital en México (art. 56 LFPC, 5 días hábiles según fuentes secundarias), Colombia (Ley 1480 art. 47 modificado por Ley 2439/2024; sentencia C-192/2026 sin leer) y Uruguay (la entrada en vigor de la Ley 20.531 y la excepción de contenido digital: un comunicado la menciona, el texto en IMPO que leí no la incluye).
- Reglas FTC de "negative option" y reembolsos para EE.UU. más allá de lo citado; no es asesoría legal.

## 7. Fuentes

- Meta, atributos personales (2026, consultada): https://transparency.meta.com/en-gb/policies/ad-standards/objectionable-content/privacy-violations-personal-attributes/ (oficial)
- Meta, prácticas comerciales inaceptables: https://transparency.meta.com/policies/ad-standards/fraud-scams/unacceptable-business-practices/ (oficial, página truncada)
- Meta, resultados poco realistas: https://transparency.meta.com/policies/ad-standards/deceptive-content/unrealistic-outcomes (oficial; no abrió, resumen por buscador)
- Meta Ads Guide, imagen feed: https://www.facebook.com/business/ads-guide/update/image/facebook-feed/link-clicks (oficial)
- Meta Ads Guide, carrusel: https://www.facebook.com/business/ads-guide/update/carousel (oficial, solo resumen)
- Art of Online Business, embudo de 27 USD, 6-abr-2026: https://www.buzzsprout.com/1866710/episodes/18816769-inside-michelle-knight-s-27-funnel-that-hit-2-5x-roas-on-facebook-instagram-ads (relato propio con números; vende cursos)
- HeroSpark, checkout y métricas, nov-2026: https://herospark.com/guias/checkout-que-converte y https://herospark.com/guias/metricas-do-infoprodutor (vendor; cifras ilustrativas)
- Hotmart, order bump: https://hotmart.com/pt-br/blog/order-bump-da-hotmart (vendor, autodeclarado)
- Systeme.io glosario: https://systeme.io/glossary/order-bump/ (vendor)
- Focus Digital 2026: https://focus-digital.co/average-upsell-conversion-rate-2026-report/ (vendor)
- Candy Rack: https://www.digismoothie.com/blog/upsell-benchmarks (ecommerce, no infoproducto)
- Kajabi: https://www.kajabi.com/blog/digital-product-upsells-and-bundles (vendor)
- Hookd, anuncios para productos digitales: https://www.gethookd.ai/learn/facebook-ads-for-digital-products-examples-cost-tips/ (vendor)
- Andromeda, guías: https://theoptimizer.io/blog/how-to-test-ad-creatives-on-meta-after-the-andromeda-update-2026-playbook y https://www.adexchanger.com/data-driven-thinking/what-metas-andromeda-update-actually-changes-and-what-it-doesnt/ (agencias; opinión)
- Specs y zonas seguras de terceros: https://billo.app/blog/meta-ads-safe-zones, https://superscale.ai/learn/meta-ad-sizes (secundarias, contradictorias entre sí)
- Jon Loomer, largo de texto: https://www.jonloomer.com/qvt/recommended-ad-copy-length/ (practicante conocido)
- Cuentas deshabilitadas: https://stubgroup.com/blog/meta-circumventing-systems-suspension-what-it-means-and-how-to-address-it/ (agencia, secundaria)
- FTC, Publishing.com, 13-abr-2026: https://www.ftc.gov/news-events/news/press-releases/2026/04/publishingcom-pay-15-million-misleading-consumers-about-how-much-income-they-could-earn-using (oficial)
- FTC, regla de reseñas y testimonios (ago-2024): https://www.ftc.gov/news-events/news/press-releases/2024/08/federal-trade-commission-announces-final-rule-banning-fake-reviews-testimonials (oficial)
- FTC, Lurn (ingresos y escasez falsa): https://www.ftc.gov/system/files/ftc_gov/pdf/FiledLurnComplaint.pdf (oficial)
- Uruguay, Ley 20.531 art. 108 (oct-2026): https://impo.com.uy/bases/leyes/20531-2026/108 (oficial; sin vigencia clara)
- Argentina (botón de arrepentimiento, 10 días): https://www.argentina.gob.ar/node/220493 y Chile (SERNAC): https://www.sernac.cl/portal/618/w3-propertyvalue-20982.html (oficiales, vistos solo por resumen)
- Brasil, arrepentimiento en cursos online: https://advocaciareis.adv.br/blog/consumidor/direito-de-arrependimento/ y https://www.conjur.com.br/?p=847778 (despacho y opinión; jurisprudencia no confirmada)
- México, art. 56 LFPC: https://www.diputados.gob.mx/LeyesBiblio/ref/lfpc.htm (oficial, no leído a fondo)
