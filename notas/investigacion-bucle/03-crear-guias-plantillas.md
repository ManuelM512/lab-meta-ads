# 03 - Crear guías y plantillas de ticket bajo con IA

Fecha del informe: 2026-12-14. Método: búsquedas genéricas y lectura de páginas; no se transcribieron videos. Casi todo lo cuantitativo viene de blogs de vendedores de herramientas, así que la confianza es media o baja y se indica en cada punto.

## 1. Lo que hay que saber

1. **Etsy endureció sus reglas en octubre de 2026 y es la plataforma más restrictiva.** Anunció el 22/10/2026 que prohíbe las "instrucciones funcionales" generadas con IA (patrones, recetas, instrucciones) y los listados sin intervención humana. Exige declarar el uso de IA en la descripción. Los packs de prompts están prohibidos desde 2024. Las planillas y plantillas no aparecen mencionadas. `[consenso]` en cuanto a la fecha, pero el detalle viene de un resumen de un tercero (Inkfluence, que vende herramientas). No pude abrir la página oficial de Etsy. Fuentes 1, 2.
2. **Gumroad, Payhip, Shopify y Google Play Books no tienen regla publicada contra producto hecho con IA**. Gumroad solo prohíbe vender acceso a servicios de IA. Hotmart dice que no hace control editorial previo y que cada productor responde por su oferta; no encontré nada específico de IA. `[demostrado]` por lectura de una tabla fechada 24/09/2026, de un tercero. Fuentes 3, 8.
3. **Meta etiqueta, el anunciante no declara, salvo política/temas sociales.** Desde el 1/6/2026 Meta detecta automáticamente medios de anuncios hechos o editados con herramientas de IA de terceros y pone "AI info" en el menú "About this ad". Una persona fotorrealista generada con las herramientas de Meta lleva la etiqueta junto a "Sponsored". La obligación de divulgación del anunciante aplica a anuncios políticos o de temas sociales. Es decir: las imágenes de anuncio con IA pueden quedar etiquetadas; el contenido del PDF no es lo que Meta evalúa. `[demostrado]`, fuente oficial. Fuentes 4, 5.
4. **El texto generado solo con prompts no tiene copyright en EE.UU.** La Oficina de Copyright (informe Parte 2, 29/1/2025) dice que los prompts solos no dan autoría; sí hay protección donde un humano aporta expresión, modifica, o selecciona y organiza el material. Consecuencia práctica: el valor defendible del producto está en la edición, estructura, ejemplos y plantillas hechos por una persona. `[demostrado]`, fuente oficial. Fuente 6. No verifiqué el régimen de Uruguay, Brasil u otros países.
5. **Copiar la estructura de un producto ajeno es en general lícito; copiar su redacción, ejemplos o diseño no.** El copyright no cubre ideas, procedimientos o sistemas (17 USC 102(b)); un tribunal de New Jersey rechazó una demanda sobre un curso porque no probó similitud en expresión protegible. Eso concuerda con la decisión de trasladar el modelo y no el contenido. `[consenso]`, resumen de abogados y bloguers, no el fallo mismo. No es asesoría legal. Fuente 9.
6. **Las causas de reembolso son más técnicas que de contenido.** Lista de un blog de producción de productos digitales: enlaces rotos o planillas copiadas apuntando a un Drive restringido, PDF con tablas cortadas por fuente sustituida, elementos Pro de Canva que bloquean a compradores gratuitos, fórmulas que fallan con datos reales (filas nuevas, fechas en otro formato), relleno repetitivo, ZIP equivocado. `[opinión]` de una sola fuente, aunque coincide con el resto del material. Fuente 7.
7. **El ticket típico es bajo y la distribución de ingresos muy desigual.** Presupuestos en Google Sheets en Etsy: de pocos dólares a unos 15 USD; el "todo en uno" más vendido de una tienda, 17,50 USD; bundles hasta 39,60 USD. Plantillas Notion: guías dan 5-29 USD para uso simple y 29-99 para sistemas completos. Una estimación modelada (no reportada por vendedores) dice que la mitad de las plantillas Notion con contador en Gumroad llevan menos de 520 USD de ingreso acumulado y el 10% superior pasa de 7.560. `[opinión]`/estimación. Fuentes 10, 11.
8. **Reembolso y fees.** Gumroad no devuelve sus comisiones cuando reembolsás; se admiten contracargos incluso con política "sin reembolsos". Hotmart ofrece garantías de 7, 15, 21 o 30 días a elección del productor y puede rechazar el reembolso si el comprador consumió el producto; en Brasil el plazo de 7 días del CDC art. 49 se considera obligatorio (fuente secundaria). `[consenso]`, con cifras de fees contradictorias entre terceros. Fuentes 12, 13.

## 2. Cómo lo hacen en la práctica

Flujo descrito por un practicante (fuente 7, un solo caso; "35 páginas con tres calculadoras de Sheets en un sábado"; el borrador lleva unos 20 minutos, el acabado es lo que consume tiempo):

1. Elegir un problema acotado y un resultado concreto (una planilla que calcula algo, un checklist que se completa en una tarde).
2. Redactar en Markdown con encabezados estrictos usando un modelo; luego maquetar (Typst, Affinity, Figma o Canva) o convertir a PDF.
3. Construir las planillas con fórmulas y probarlas con casos límite: celdas vacías, ceros, negativos, fechas bisiestas.
4. Comprimir el PDF: 300 DPI si se imprime, 150 DPI si es solo pantalla. Entregar Letter y A4 en subcarpetas.
5. Probar la compra: checkout al 100% de descuento, recibir el correo, descomprimir el ZIP en el teléfono, duplicar la planilla desde un navegador sin sesión.
6. Escribir en el listado las notas de compatibilidad y poner en la página 2 del PDF una nota de solución de problemas. Mantener changelog.

Referencias de formato que aparecen repetidas:
- Planillas de finanzas personales, calendarios de contenido, CRM livianos y sistemas de productividad concentran gran parte de las ventas de plantillas (fuente 10, de un vendedor de plataforma: confianza baja).
- Etsy: máximo 20 MB por archivo y 5 archivos por listado (fuente 7).
- No encontré extensión "óptima" medida de las guías en PDF. El único dato es que un PDF fino de 29 USD es el ejemplo de lo que los compradores rechazan (fuente 7).

## 3. Qué se puede automatizar y qué no

| Paso | Quién | Herramienta o dato |
|---|---|---|
| Temario original a partir de la ficha del producto fuente | Programa prepara, persona decide | Modelo con la ficha pública (promesa, formato, temario público); regla: no usar texto ajeno |
| Redacción del contenido | Programa | Modelo; pedir ejemplos resueltos con cifras inventadas pero coherentes y marcadas como ilustrativas |
| Verificación de cifras y afirmaciones | Programa marca, persona verifica | Extraer cada número y afirmación factual a una lista con fuente obligatoria; la persona valida las que no tengan fuente |
| Originalidad frente a la fuente | Programa mide, persona firma | Comparar n-gramas y similitud semántica contra el texto capturado de la fuente; informe con umbral |
| PDF diseñado | Programa | HTML + CSS de impresión con WeasyPrint (sin navegador, necesita librerías nativas) o Playwright `page.pdf()` (render de navegador, necesita binarios). Typst da mejor tipografía pero exige reescribir en su sintaxis. Fuente 14 (comparativas de terceros) |
| Planilla con fórmulas | Programa | openpyxl escribe fórmulas sin valores calculados; hay que recalcular con LibreOffice headless (`soffice --headless --convert-to xlsx`) para tener valores en caché. El ajuste de "nunca recalcular" de LibreOffice para archivos Excel puede dejar valores viejos. Fuente 15 |
| Prueba de planilla | Programa | Matriz de casos límite sobre el libro recalculado |
| Plantillas Notion/Canva | Solo persona | Notion y Canva no tienen exportación confiable por programa para compartir como plantilla; las duplicaciones y enlaces de compartir se crean a mano. No lo confirmé en documentación oficial |
| Revisión de calidad y firma | Solo persona | Ver sección 4 |
| Prueba de compra y entrega | Persona, con checklist que arma el programa | Compra al 100% de descuento, ZIP en teléfono |

## 4. Reglas y números para el software

Todas son propuestas de partida; la fuente indica de dónde sale y la confianza.

- Si el producto se vende en Etsy, entonces bloquear la publicación de guías funcionales (instrucciones, recetas, patrones) generadas por IA y exigir revisión humana documentada más texto de divulgación en la descripción. Confianza media (fuentes 1, 2).
- Si el producto contiene un pack de prompts como entrega principal, entonces no ofrecerlo en Etsy. Confianza media (fuente 1).
- Si una imagen de anuncio fue hecha con IA, entonces avisar que Meta puede etiquetarla "AI info" y que una persona fotorrealista generada va más visible. Confianza alta (fuente 4).
- Si el anuncio toca temas sociales o políticos, entonces exigir declaración de IA. Fuera de alcance de la v1 (sin salud, ingresos prometidos ni finanzas). Confianza alta (fuente 5).
- Si una cifra, fecha, ley, precio o afirmación factual no tiene fuente en el informe de control, entonces el producto no pasa a firma. Criterio de diseño, no de una fuente.
- Si la similitud textual con la fuente de inspiración supera un umbral, entonces reescribir ese tramo. No hay umbral publicado; sugiero partir de 0 coincidencias de 8 palabras seguidas, a calibrar. Confianza baja.
- Si el producto trae planilla, entonces el programa debe recalcular el libro y verificar que ninguna celda con fórmula esté vacía ni dé error, con casos de celda en blanco, cero, negativo y fecha. Confianza media (fuentes 7, 15).
- Si el producto trae PDF, entonces comprobar fuentes incrustadas, texto seleccionable, apertura en Chrome y en un visor distinto, sin títulos huérfanos ni tablas cortadas, versión Letter y A4 (para Latinoamérica, A4 como principal salvo mercados que usan Carta como México). Confianza media (fuente 7).
- Si el archivo se entrega por enlace de Drive o Sheets, entonces probar el enlace desde sesión cerrada. Confianza media (fuente 7).
- Si el producto incluye Canva, entonces verificar que no use elementos Pro. Confianza media (fuente 7).
- Entrega mínima: bienvenida con qué es cada archivo, por dónde empezar y un "primer resultado" posible en menos de 15 minutos (la cifra es mía, sin fuente), correo de soporte y changelog. El principio de nota de solución de problemas en página 2 sale de la fuente 7.
- Garantía: elegirla coherente con la plataforma (Hotmart 7-30 días, Gumroad 30 días o ninguna). En Brasil el arrepentimiento de 7 días aplica igual. Confianza media (fuentes 12, 13).
- Cada archivo exportado debe llevar su registro de originalidad: prompts usados, versión del modelo, ediciones humanas, quién aprobó y cuándo. Sirve para la defensa de autoría (fuente 6) y para disputas. Criterio de diseño.

Qué hace que se perciba valioso (todo `[opinión]`, de fuentes de vendedores): especificidad de un caso, ejemplos resueltos, plantillas que ahorran trabajo real, resultado rápido; lo contrario es relleno repetitivo (fuente 7). No encontré datos medidos que cuantifiquen la tasa de reembolso por tipo de producto.

## 5. Riesgos

- **Plataforma**: Etsy puede retirar el listado y la tienda si detecta producción masiva sin intervención humana o guías funcionales de IA. La regla se aplicó en octubre de 2026 y puede seguir moviéndose.
- **Plataforma, sin regla escrita**: "sin regla publicada" no es garantía; todas aplican calidad, copyright y contenido engañoso (fuente 3).
- **Copyright**: texto sin aporte humano no es protegible; otro puede copiarlo. Copiar redacción, ejemplos o diseño de la fuente es infracción aunque la estructura sea libre (fuentes 6, 9).
- **Promesas**: la FTC persigue afirmaciones de ingresos sin sustento y reembolsos negados en negocios "con IA" (Operation AI Comply, sept. 2024, y un caso posterior contra Air AI cuya fecha no pude confirmar). Sin promesas de ingresos, como ya decidió el dueño. Fuente 16.
- **Contracargos**: Gumroad puede suspender cuentas con demasiadas disputas ganadas por compradores (fuente 12).
- **Errores típicos**: cifras inventadas por el modelo, fórmulas que se rompen con datos reales, enlaces rotos, ZIP equivocado, elementos Pro de Canva.

## 6. Lo que no encontré o no pude confirmar

- La página oficial de Etsy con el texto exacto de octubre de 2026 (solo un resumen de tercero), y si cubre planillas y plantillas.
- Política de IA de Hotmart y de plataformas latinoamericanas para productores.
- Tasas de reembolso por formato; extensión óptima de guías; qué incluye el producto que mejor convierte. Solo hay anécdotas.
- Titularidad del texto generado por IA en Uruguay, Brasil, México o Argentina.
- Umbrales de similitud usados en la práctica; herramientas específicas de comprobación de originalidad entre idiomas (el traslado EE.UU. a español lo complica).
- Videos de procesos completos: no transcribí ninguno.
- Gumroad: cifras de comisiones contradictorias entre terceros; fecha del cambio de pago mínimo no confirmada oficialmente.
- Si Notion y Canva admiten generar plantillas por programa.

## 7. Fuentes

1. https://www.inkfluenceai.com/blog/etsy-ai-rules-update-october-2026 - Inkfluence AI, revisada 9/12/2026. Resume reglas de Etsy; vendedor de herramientas, sin leer la fuente oficial.
2. https://www.etsy.com/legal/creativity - Etsy, normas oficiales (solo aparecía como título; no leído). Sirve para verificar la fuente 1.
3. https://www.inkfluenceai.com/learn/can-you-sell-ai-generated-books - Inkfluence AI, 24/9/2026. Tabla de reglas de 10 plataformas; vendedor de herramientas.
4. https://about.fb.com/news/2025/02/gen-ai-transparency-metas-ads-products/ - Meta, feb. 2025, actualizada junio 2026. Oficial.
5. https://about.fb.com/news/2026/02/meta-prepares-for-2026-us-midterms/ - Meta, 2026. Oficial; divulgación en anuncios políticos o sociales.
6. https://www.copyright.gov/newsnet/2025/1060.html - Oficina de Copyright de EE.UU., 29/1/2025. Oficial.
7. https://www.needsomefun.net/best-ai-tools-for-digital-products/ - blog de herramientas, fecha no confirmada. Flujo, controles y causas de reembolso; un solo autor, sin datos propios.
8. https://hotmart.com/en/legal/purchase-terms - Hotmart, términos de compra. Oficial.
9. https://www.thompsoncoburn.com/insights/faculty-ip-dispute-highlights-tensions-over-online-course-ownership/ - bufete, resumen del caso Roshan v. NJIT; secundaria. Más 17 USC 102(b).
10. https://www.sendowl.com/blog/tips-and-advice/best-selling-notion-template-categories - SendOwl, vendedor de plataforma; confianza baja.
11. https://insightraider.com/es/answers/how-much-can-you-make-selling-notion-templates-on-gumroad - estimación modelada, no ingresos reportados.
12. https://help.gumroad.com/article/51-what-is-gumroads-refund-policy - Gumroad, oficial (leído solo por resumen); fees según terceros como checkoutpage.com/blog/gumroad-fees.
13. https://help.hotmart.com/en/article/360061973392/ - Hotmart, ayuda oficial sobre reembolsos; art. 49 CDC según Reclame Aqui.
14. https://www.pistack.xyz/posts/2026-06-25-self-hosted-pdf-document-generation-weasyprint-wkhtmltopdf-typst-pagedjs/ y https://dev.to/demetrat/how-to-generate-a-pdf-from-html-in-2026-420g - comparativas de terceros, 2026.
15. https://hackernoon.com/how-to-generate-recalculate-and-validate-excel-workbooks-with-python - HackerNoon, y hilos de openpyxl y LibreOffice; comunidad.
16. https://www.ftc.gov/news-events/news/press-releases/2024/09/ftc-announces-crackdown-deceptive-ai-claims-schemes - FTC, 25/9/2024. Oficial.
