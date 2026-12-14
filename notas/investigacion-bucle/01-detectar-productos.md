# 01 - Detectar infoproductos que ya venden con pauta, y estimar cuánto venden

Fecha: 2026-12-14. Metas: M1 (detectar) y M2 (estimar desempeño ajeno).

Aviso de método: casi todo lo que hay en la web sobre "ganadores en la Biblioteca" es de vendedores de herramientas y trata de dropshipping, no de infoproductos. No encontré a ningún practicante que muestre números de infoproductos de ticket bajo detectados por este camino. Lo que sigue separa lo documentado oficialmente de lo que afirman los vendedores. Las listas de dominios marcadas como "conocimiento previo" no las pude verificar en documentación oficial.

## 1. Lo que hay que saber

1. La API oficial de la Biblioteca no sirve para anuncios comerciales fuera de la UE. La referencia de Graph API dice textualmente que los anuncios que no llegaron a ninguna ubicación de la UE solo se devuelven si tratan temas sociales, elecciones o política. [demostrado: documentación oficial] (developers.facebook.com/docs/graph-api/reference/ads_archive)
2. Alcance y rango de gasto de anuncios comerciales existen solo para entregas en la UE (y, según un tercero, el Reino Unido). Para EE.UU., Brasil y Latam no hay gasto, alcance ni segmentación en anuncios comerciales. [demostrado: Meta + consenso de varias herramientas]
3. Las señales indirectas son solo de supervivencia, no de venta: días activo, duplicados, cantidad de anuncios activos. Hasta los vendedores de herramientas lo admiten: "days running" solo muestra supervivencia (anuncios olvidados, siempre activos baratos). [consenso, fuentes con interés comercial] (Brandsearch, nov 2026)
4. La Biblioteca no deduplica, no ordena y no tiene búsqueda por texto del cuerpo del anuncio entre anunciantes, según Brandsearch (abr 2026). Esto contradice a las guías que recomiendan "buscar palabras"; la búsqueda por palabra clave existe en la interfaz y en la API (`search_terms`, 100 caracteres), pero con las limitaciones de la afirmación 1. [opinión de un tercero; a verificar en la interfaz]
5. Los rankings de plataformas son la mejor señal pública de ventas reales, pero cada uno tiene un sesgo: la "temperatura" de Hotmart llega hasta 150 grados y no publica la fórmula (incluye tasa de reembolso, según la ayuda en portugués); la "gravity" de ClickBank cuenta afiliados distintos con comisión en 12 semanas y no es de ingresos. [demostrado: documentación de cada plataforma]
6. La señal más fuerte cruza dos fuentes independientes: anuncio con muchas copias y larga permanencia más producto "caliente" en un mercado de afiliados. Ninguna de las dos mide ganancia. [consenso]
7. La estimación de gasto ajeno es un modelo (alcance x frecuencia x CPM), nunca un dato. No encontré ninguna medición independiente de su error. [consenso de que es un modelo; error sin dato]
8. La recolección automatizada logueada está prohibida por los términos de Meta; la de datos públicos sin sesión quedó sin sanción contractual en Meta v. Bright Data (ene 2024, fallo de primera instancia, Meta retiró la demanda). Es una zona gris, no un permiso. [demostrado: fallo; alcance discutido por juristas]

## 2. Cómo lo hacen en la práctica

Procedimiento que describen las guías (todas de proveedores; los umbrales son sugerencias, no reglas oficiales):

1. Buscar en la Biblioteca por palabra de nicho, filtrando país, idioma, `media_type` y estado activo. Para infoproductos: "ebook", "guía", "plantilla", "planilha", "método", "curso", "masterclass", "checklist", "pack", "descarga", "garantía de 7 días" y verbos de promesa. Es conocimiento de oficio; ninguna fuente lo valida con tasas de acierto.
2. Agrupar por anunciante (Página) y contar anuncios activos. Una guía usa "30 días o más y 3 o más copias del mismo creativo" como candidato (Adligator, versión en portugués, sin fecha clara). Otra usa 14+ días como señal y 60+ como "casi seguro rentable" (AdMapix 2026). Brandsearch advierte que sin ranking de movimiento esos números puntúan igual a un anuncio olvidado.
3. Mirar la tendencia: volcar el contador de anuncios activos cada pocos días. Brandsearch registró un anunciante pasando de 229 a 499 anuncios en 15 días (jul 2026); un snapshot único no dice nada.
4. Abrir la página de destino y confirmar que es una venta directa de producto digital (ver sección 4).
5. Cruzar con el mercado de origen: temperatura Hotmart, gravity ClickBank, ranking en Kiwify, Gumroad Discover, Etsy, Whop.
6. Para estimar gasto, solo donde hay datos de la UE: alcance total UE, multiplicado por frecuencia y CPM europeo. Una extensión de Chrome del vendedor Brandsearch dice separar "100 EUR/día de 2.000 EUR/día", sin mostrar fórmula ni CPM.

Rankings de plataformas: Hotmart sugiere un rango 30-70 de temperatura como razonable (sobre 70 hay más competencia, bajo 30 poca venta; regla práctica del blog de Hotmart, no umbral oficial). ClickBank sugiere gravity de 50 a 200 y aclara que no existe un valor "bueno" universal. Gumroad: un análisis de terceros de unos 146.000 productos halló mediana de 111 copias en los listados con ranking y mucha concentración en pocos productos; Etsy, Amazon, Gumroad y Payhip no publican ventas por tipo de producto.

## 3. Qué se puede automatizar y qué no

| Paso | Quién | Dato o herramienta |
|---|---|---|
| Capturar anuncios por palabra y país | Programa, con riesgo contractual si no es la API | API oficial solo cubre UE y política; el resto exige captura de la interfaz pública (zona gris) o proveedor pago |
| Contar copias, agrupar por anunciante y dominio, medir permanencia | Programa | Campos de inicio de entrega y repetición de texto/creativo; requiere snapshots periódicos para tendencia |
| Clasificar si es infoproducto (dominio de checkout, palabras, precio) | Programa prepara, persona confirma | Reglas de la sección 4 más lectura de la página |
| Leer precio, bump, garantía, temario, bonos de la página pública | Programa prepara | Extracción de HTML o captura; el bump a veces solo aparece dentro del checkout |
| Consultar temperatura/gravity/rankings | Programa donde la plataforma ofrece lista pública; si exige login de afiliado, lo hace una persona | Mercado de afiliados de Hotmart requiere cuenta |
| Estimar gasto desde alcance UE | Programa, con rango y etiqueta "modelado" | Alcance UE y CPM europeo supuesto |
| Decidir que un producto "vende" | Persona | Ninguna señal pública prueba ventas |

## 4. Reglas y números para el software

Reconocer infoproducto de ticket bajo (conocimiento previo, a validar contra capturas reales):

- Si el enlace del anuncio o la página final redirige a un dominio de checkout de la lista, entonces es producto digital con compra directa. Confianza media-alta para los que figuran en las listas siguientes.
- Dominios de checkout, Brasil: `pay.hotmart.com` (confirmado por BuiltWith, unas 42.700 webs; afiliados usan `go.hotmart.com` y `hotm.art`, conocimiento previo), `pay.kiwify.com.br` y `kiwify.app` (sin confirmar), `sun.eduzz.com` (aparece en escáneres de reputación), `checkout.perfectpay.com.br/pay/...` (aparece en escáneres), `pay.cakto.com.br` (aparece en escáneres), `payment.ticto.app`, `pay.hubla.com.br`, `checkout.braip.com`, Monetizze, `payfast.greenn.com.br` (sin confirmar).
- Dominios, EE.UU. e internacional: `hop.clickbank.net` y `*.pay.clickbank.net` (conocimiento previo; ClickBank actúa como comerciante de registro según su propia comparación), `digistore24.com` (admite dominio propio, por lo que el patrón puede esconderse; documentado en su ayuda), `gumroad.com/l/...` y `*.gumroad.com`, `stan.store/<usuario>`, `whop.com/...`, `payhip.com/b/...`, `thrivecart.com`, `samcart.com`, `sell.teachable.com`, `etsy.com/listing/...`, `systeme.io`. Todos conocimiento previo salvo Digistore24.
- Si la plataforma permite dominio propio, entonces el dominio no delata nada; hay que mirar huellas en el HTML (scripts de la plataforma, formularios incrustados). Este es un punto ciego del reconocimiento por dominio.
- Si el precio visible es único y bajo y hay un temario/lista de módulos, garantía de N días y bonos, entonces tratarlo como infoproducto de ticket bajo. El umbral de "bajo" lo debe fijar el diseño por moneda; no hay fuente que lo cuantifique.
- Si el anuncio muestra anunciante con 3 o más copias del mismo creativo y 30 o más días, marcar "candidato" (valor por defecto, confiabilidad baja; fuente: vendedores). Si hay 60 o más días, subir a "persistente", sin tratarlo como prueba.
- Si la tendencia de anuncios activos sube entre dos snapshots, subir la señal; si hay un solo snapshot, no puntuar la tendencia (Brandsearch).
- Si el ranking de plataforma es alto pero la tasa de reembolso es alta o desconocida, no confirmar el producto (Hotmart incluye reembolsos en su temperatura).
- Si el país de entrega no incluye la UE, entonces gasto y alcance son "sin dato", no cero (Brandsearch: la ausencia puede significar que no corre en Europa).
- Estimación de gasto UE: mostrar siempre rango y etiqueta "modelado", nunca un valor puntual. Confiabilidad: desconocida, sin validación independiente.

## 5. Riesgos

- Términos: Meta prohíbe recolección automatizada con sesión iniciada. El fallo Bright Data cubre solo el acceso sin sesión y es de primera instancia; no es garantía. Usar cuenta personal con un scraper arriesga esa cuenta, que podría ser la misma de la pauta.
- Los scrapers de terceros (Apify y similares) trasladan el riesgo al usuario; uno de ellos advierte que se requiere token propio.
- Error de fondo: confundir permanencia con rentabilidad; confundir "mucha copia" con éxito (rociado de lanzamiento); premiar saturación.
- Las páginas con precios y garantías son material con derecho de autor; extraer el modelo, no copiar texto.
- Hotmart prohíbe ciertas promesas; ClickBank tiene ofertas con claims dudosos de salud e ingresos. La meta ya excluye esos nichos.

## 6. Lo que no encontré o no pude confirmar

- Cualquier cifra de venta real de un infoproducto estimada con error medido. No hay estudios independientes.
- Si el filtro por idioma y la búsqueda por texto de la interfaz actual siguen igual que en 2025; solo hay referencia de un tercero.
- Qué campos exactos devuelve hoy la API para anuncios de la UE (la página que leí no lista `eu_total_reach` ni las edades); hay que leer la referencia de `ArchivedAd`.
- Los términos actuales textuales de Meta sobre la Biblioteca (no los leí en la fuente primaria) y los requisitos de acceso a la API (la página solo habla de "usuarios autorizados").
- Los dominios de checkout de Kiwify, Eduzz, Ticto, Hubla, Braip, Monetizze y ClickBank no se pudieron confirmar en documentación oficial.
- Rankings públicos de Kiwify, Eduzz, Whop y Stan: no encontré documentación de cómo se calculan ni si son accesibles sin cuenta.
- Particularidades de EE.UU. vs. Brasil en la Biblioteca (idioma, rotación de anuncios, prácticas locales): no hay fuente fiable; por conocimiento previo, en Brasil abundan anuncios de VSL/webinar con pasos intermedios (página de captura, WhatsApp, Telegram) antes del checkout, lo que dificulta leer precio desde el anuncio, y en EE.UU. abundan los funnels con quiz/VSL y upsells posteriores a la compra que no se ven desde afuera. Sin verificar.
- Estimación por tráfico (SimilarWeb y similares): no la investigué a fondo; los checkouts de plataformas comparten dominio, así que el tráfico del dominio no distingue productos.

## 7. Fuentes

- Meta, Graph API, referencia de `ads_archive` (developers.facebook.com/docs/graph-api/reference/ads_archive/). Documentación oficial, versionada, leída 2026-12-14. Regla de no-UE solo política, parámetros y límites (`search_terms` 100 caracteres, 10 Page IDs).
- Meta Transparency, Ad Library tools (transparency.meta.com/en-gb/researchtools/ad-library-tools/), leída 2026-12-14. Oficial. API para política y anuncios entregados en la UE; anuncios UE archivados 1 año tras la última impresión.
- Brandsearch, "Meta Ad Library Competitor Analysis" y "limitations/gaps" (brandsearch.co/blog/meta-ad-library-limitations-gaps), 11 abr 2026. Vendedor de herramienta; datos propios; útil por sus límites declarados.
- Brandsearch, "winning ad profitability signals" (brandsearch.co/blog/winning-ad-profitability-signals), 15 nov 2026. Mismo sesgo; admite que días activo solo mide supervivencia.
- Brandsearch, extensión de alcance UE (brandsearch.co/blog/meta-ad-library-eu-reach-chrome-extension), 12 abr 2026. Vendedor; no explica el cálculo de gasto.
- AdMapix, "Find Winning Products on Facebook Ads Library (2026)" (admapix.com). Vendedor; umbrales de 14 y 60 días; dropshipping.
- Adligator, versión portuguesa "como achar produtos vencedores" (adligator.com/pt/blog/...). Vendedor; umbral 30 días y 3 copias.
- Hotmart, ayuda "O que é a Temperatura de um produto?" (help.hotmart.com/pt-br/article/209209447). Oficial; rango hasta 150; sin fórmula. Resumen de buscador, no pude leer el cuerpo completo.
- Hotmart, blog sobre temperatura y rango 30-70 (hotmart.com/es/blog/hotmart-temperatura). Oficial pero regla práctica.
- ClickBank, "Gravity Score Explained" (clickbank.com/blog/clickbank-gravity-score). Oficial; 12 semanas, afiliados únicos, sugiere 50-200.
- BuiltWith, Hotmart Checkout (trends.builtwith.com/payment/Hotmart-Checkout). Tercero; confirma `pay.hotmart.com`.
- Digistore24 ayuda, "Using custom domains" (help.digistore24.com). Oficial; el checkout puede ir en dominio propio.
- TechCrunch, 24 ene 2024, y JD Supra / Farella Braun, sobre Meta v. Bright Data. Prensa y despacho de abogados; fallo de primera instancia.
- Adnova, "find competitors meta adspend" (adnova.ai/blogs/find-competitors-meta-adspend). Vendedor; describe el modelo alcance x frecuencia x CPM y su sesgo.
- Reportes de Gridinsoft y siteconfiavel sobre `sun.eduzz.com`, `checkout.perfectpay.com.br`, `pay.cakto.com.br`. Escáneres automáticos; solo prueban que esos hosts existen.
- Alidropship / insightraider, mejores ventas en Gumroad (2026). Terceros; cifras estimadas, direccionales.
