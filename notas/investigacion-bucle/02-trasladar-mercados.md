# 02 - Trasladar un infoproducto entre mercados e industrias

Fecha del informe: 2026-12-14. Metas: M3 (trasladar). Búsquedas genéricas, sin datos del proyecto. Advertencia general: casi todo el material público sobre este tema es contenido de plataformas (Hotmart, Kiwify, Stan) o de proveedores de benchmarks. Hay muy pocos casos con números propios verificables; donde falta evidencia lo digo.

## 1. Lo que hay que saber

1. **Meta publica datos de gasto y alcance solo para anuncios políticos y para anuncios que llegaron a la UE.** Para anuncios comerciales de Latam o Brasil no hay gasto ni impresiones; solo texto, fechas, plataformas y estado activo. La API exige `ad_reached_countries` y los anuncios que no llegaron a ningún país de la UE solo se devuelven si son políticos o sociales. [demostrado: documentación oficial `ads_archive`; el detalle de "sin gasto fuera de la UE" lo repiten varias fuentes de terceros, [consenso]]. Consecuencia: el hueco en el destino se infiere por cantidad y antigüedad de anuncios, no por dinero. España es la excepción útil: al estar en la UE sus anuncios sí traen bandas de alcance.
2. **La permanencia de un anuncio activo es la señal de "funciona" más usada, pero es indirecta.** Las guías la usan (el umbral de 14 días viene de un raspador de terceros, no de Meta) y ningún practicante muestra una tasa de acierto. [opinión, repetida por varios]
3. **Traducir sin localizar rinde poco.** Los casos hallados son anecdóticos: un desarrollador cuya versión traducida vendió "un puñado" frente al original; Gritty Spanish pagó unos USD 2.000 de traductor y no fue rentable tras la pauta, aunque más tarde llegó a unos USD 5.000 mensuales. Hotmart, interesada, insiste en que localizar no es traducir palabra por palabra. [consenso débil; casos anecdóticos]
4. **Brasil y el mundo hispano están en etapas distintas.** Un directivo de Hotmart dijo que México y Colombia van unos cuatro años por detrás de Brasil en madurez de infoproductos. Eso favorece traslados Brasil a Latam hispana, pero la cifra es de una empresa que vende la tesis. [opinión interesada]
5. **El medio de pago condiciona la conversión.** En Brasil, según Adyen, alrededor del 80 % de los pagos de e-commerce es en cuotas y Pix es estándar; en México pesan OXXO, SPEI y meses sin intereses; en Colombia PSE y billeteras como Nequi. [consenso; fuentes de procesadores de pago]
6. **Los CPM de Latam son de 4 a 8 veces más bajos que los de EE.UU., pero las fuentes se contradicen entre sí** (ver sección 4). [consenso en el orden de magnitud; no en cada país]
7. **Copiar la estructura y el título no infringe derecho de autor en general; copiar el texto, las imágenes o hacer una traducción sin permiso sí.** Los anuncios además pueden rechazarse por infracción de propiedad intelectual. [consenso en la regla general; no es asesoría legal]
8. **El traslado "misma región, otra industria" no tiene casos documentados con cifras.** Solo hay consejo genérico de nichar plantillas (guías de Thinkific, entrevistas) y un artículo con una tasa de fracaso del 85 % para vendedores de Canva sin fuente. [opinión]

## 2. Cómo lo hacen en la práctica

Procedimiento reconstruido de guías de Hotmart, Stan y de la documentación de la Biblioteca; no hay un único practicante que lo muestre completo.

1. **Elegir origen con señales de venta**: anuncios activos largos con varias variantes, producto en marketplace con ventas visibles (Hotmart muestra ranking y "temperatura").
2. **Descomponer el modelo**: promesa, formato (planilla, guía, pack de plantillas), precio de origen, bump, garantía. Es el modelo lo que se traslada, no el contenido.
3. **Mirar el destino en la Biblioteca de Anuncios**: país destino, "Todos los anuncios", activos; buscar por palabras en el idioma local (la búsqueda no se traduce; límite de 100 caracteres). Contar anunciantes distintos, antigüedad y variantes.
4. **Mirar plataformas locales**: marketplace de Hotmart por país, Mercado Libre, Etsy, Kiwify (Brasil), y los resultados de búsqueda en español local.
5. **Fijar precio local** (sección 3) y **localizar** (sección 5 de este mismo informe, ver subsección Localización).
6. **Probar con presupuesto chico** y criterio de muerte previo. Esto se desarrolla en el informe 06.

Umbrales de competencia (todos [opinión]; no encontré datos que los respalden): cero anunciantes del producto en el destino puede ser hueco o falta de demanda, y por sí solo no prueba nada; entre unos pocos y una decena de anunciantes con anuncios de más de 30 días indica demanda pagada y espacio; decenas de anunciantes con copias casi idénticas indica saturación.

### Precio

- **Brasil**: definición operativa de low ticket "hasta unos R$ 100" (Nubimetrics) o "hasta unos USD 100" (Hotmart en inglés); ejemplos de planillas de control financiero. Un artículo de 2026 da un CPL de R$ 2 a R$ 8 para infoproductos. Sobre una venta de R$ 27, una tarifa fija de R$ 1 es 3,7 % del precio (HeroSpark): el costo fijo de plataforma manda en tickets bajos. Kiwify cobra 4,99 % + R$ 1 frente a 9,9 % + R$ 1 de Hotmart, según un blog de terceros.
- **EE.UU.**: tripwire de USD 7 a 37; ejemplos de USD 27, 37 y 47 (Stan).
- **Latam hispana**: no encontré un informe con ticket medio por país. Solo ejemplos sueltos en Hotmart (ebook con plantillas a USD 25; otro a USD 8,50). No afirmo rangos por país; hay que medirlos en el marketplace destino.
- Regla práctica de las fuentes: no poner precios bajos por miedo, porque señalan que el producto no resuelve algo serio (HeroSpark, SendPulse).

### Localización

Fuente: Translated.com y un estudio académico (arXiv 2505.09902).
- Voseo: se usa en Argentina, Uruguay y Paraguay, y en Centroamérica; el tuteo domina en Chile, Perú, México y el área andina (con matices: en Colombia y Chile hay voseo en ciertos registros).
- Vocabulario: "computadora" en Latam frente a "ordenador" en España, "celular" frente a "móvil".
- El español neutro sirve para contenido de arriba del embudo; en la compra, la regionalización importa más.
- Un autor señala que el público latinoamericano tolera el español de España más que al revés [opinión, una sola fuente].
- No encontré ejemplos documentados de fallos de anuncios por modismos ni comparativas por país (México, Argentina, Colombia, Chile, Uruguay, España) con un mismo producto.

## 3. Qué se puede automatizar y qué no

| Paso | Programa solo | Programa prepara, persona decide | Solo persona |
|---|---|---|---|
| Detectar producto origen y descomponer modelo | Extraer promesa, precio, formato de capturas | Priorizar | |
| Contar anunciantes y antigüedad en destino | Sí, vía API (`ad_reached_countries`, `search_terms`, `languages`, fechas) o la web | Interpretar saturación | |
| Búsqueda en marketplaces locales | Parcial (páginas públicas) | Sí | |
| Estimar si el hueco es real | | Sí, con umbrales del punto 4 | Juicio final |
| Fijar precio local | Calcular conversión y bandas | Sí | Elegir |
| Localizar copy | Borrador con vocabulario por país | Sí | Revisión de modismos por hablante nativo |
| Revisar legalidad y marca | Búsqueda de coincidencias de título y marca | Sí | Decisión |
| Elegir país de entrada | Ranking con costo y medios de pago | Sí | Elegir |

Dato clave para el software: la API fuera de la UE no devuelve gasto, así que la estimación de rendimiento ajeno (M2) es solo de permanencia y cantidad.

## 4. Reglas y números para el software

Confiabilidad: A = documentación oficial, B = varias fuentes, C = una fuente o blog.

- Si el anuncio no llegó a la UE, no esperar gasto ni alcance; marcar "sin dato". (A)
- Consultar siempre con `ad_reached_countries`, `languages` y `search_terms` en el idioma local; no traducir la palabra clave. (A)
- Para anuncios inactivos, no confiar en el histórico: fuera de la UE solo se ve lo activo, o lo reciente. (C; la regla de "30 días" viene de guías de terceros)
- Si hay anuncios activos de más de 14 días con varias variantes, tratar como señal débil de que rinde. (C)
- Si hay 0 anunciantes del producto en el destino, no declarar hueco hasta comprobar demanda orgánica (búsquedas, marketplace). (opinión)
- Si el precio fijo de la plataforma supera 5 % del ticket, alertar. (derivado de HeroSpark; B)
- CPM orientativos de Facebook en USD (Lebesgue, julio 2026, sin método publicado): EE.UU. 16,08; España 6,65; México 3,92; Brasil 2,63; Chile 2,44; Colombia 2,00; Argentina sin dato. (C) AdAmigo publicó medianas por país (ago 2025 a ago 2026) pero no pude leer la tabla. Stackmatix llama a Chile el más caro de Latam y contradice a Lebesgue. Otro blog (Adligator) da 2,00 a 3,50 para México y 2,50 a 4,00 para Brasil. Adamigo da EE.UU. con CPM 23 y CPC 2,69. Por eso: usar estos valores solo como valor por defecto editable y reemplazarlos por los de la propia cuenta.
- Si el país destino tiene CPM menor pero ticket menor, comparar con CPM / ticket y no con CPM solo. (opinión)
- Marcar como obligatorio el texto original: ningún texto, imagen ni título de marca ajenos en anuncios ni página. (A para la política de Meta)

Orden de países a atacar primero (opinión, no encontré fuente que lo demuestre): México por tamaño y medios de pago diversos; Colombia por CPM bajo; Argentina por voseo propio y cuotas, con riesgo de moneda; Chile y Uruguay por menor volumen; España si se quiere ver datos de alcance en la Biblioteca. Uruguay es el origen del operador, no se encontró un benchmark propio.

## 5. Riesgos

- **Derecho de autor**: protege la expresión, no las ideas ni los procedimientos (Copyright Office, sec. 102). Títulos, nombres y frases cortas no se protegen por derecho de autor, pero pueden protegerse como marca. Una traducción es una obra derivada (Circular 14): traducir un producto ajeno sin permiso es un riesgo. No encontré un texto oficial sobre plantillas y estructura; es un hueco.
- **Plataformas**: Hotmart puede rechazar o retirar productos que violen derechos de terceros y suspender o bloquear cuentas; define al productor como quien tiene los derechos o autorización. Su blog distingue plagio directo, indirecto y conceptual y advierte que reescribir con otras palabras tampoco es buena idea. No pude confirmar la cláusula sobre traducciones.
- **Meta**: rechaza anuncios que infringen propiedad intelectual tras denuncia o por señales, y aplica política de infractores reiterados a cuentas.
- **Errores típicos**: traducir en vez de localizar; copiar un precio de EE.UU. sin ajustar; ignorar el medio de pago local; confiar en el rankings de "producto ganador" de herramientas de terceros.
- Jurisdicción: las leyes de autor de Uruguay, Brasil y cada país destino difieren; no las revisé.

## 6. Lo que no encontré o no pude confirmar

- Casos con números de alguien que haya llevado un producto de EE.UU. o Brasil al mercado hispano.
- Ticket medio por país de Latam en 2025-2026; solo ejemplos sueltos.
- CPC por país de Latam y CPM de Argentina y Uruguay; las fuentes de CPM se contradicen.
- Qué cantidad de competencia es "buena señal": mis umbrales son criterio, no datos.
- Diferencias de rendimiento entre México, Argentina, Colombia, Chile, Uruguay y España con un mismo producto.
- La tabla de AdAmigo (la página no la mostró) y el informe de Hotmart Latam 2025 (PDF escaneado, sin texto legible; quedó en la carpeta de resultados de herramientas).
- Si la web de la Biblioteca muestra todos los anuncios activos comerciales de cualquier país (lo usan las guías) frente a la API, que sí los restringe; la web no la verifiqué directamente.
- La cláusula de Hotmart sobre traducciones sin permiso; la regla exacta de Meta sobre productos derivados.
- Tratamiento de IVA o impuestos a productos digitales en Uruguay, Argentina y México.
- Un caso verificable de traslado a otra industria.

## 7. Fuentes

- Meta, Graph API `ads_archive`. https://developers.facebook.com/docs/graph-api/reference/ads_archive/ (vigente 2026). Oficial; fuente principal sobre parámetros y límites.
- Meta, políticas de anuncios, derechos de autor y marcas. https://transparency.meta.com/policies/ad-standards/intellectual-property-infringement/copyright-and-trademarks (vigente 2026). Oficial.
- Meta, anuncio sobre fin de anuncios políticos en la UE. https://about.fb.com/news/2025/07/ending-political-electoral-and-social-issue-advertising-in-the-eu/ (julio 2025). Oficial.
- Lebesgue, CPM por país. https://lebesgue.io/?p=305 (julio 2026). Sin método; orientativo.
- AdAmigo, benchmarks por país. https://www.adamigo.ai/blog/meta-ads-cpm-cpc-benchmarks-by-country-2026 (actualizado dic. 2026). Datos propios de cuentas; tabla no legible para mí.
- Adligator y Stackmatix, CPM por país. https://adligator.com/blog/meta-ads-cpm-by-country-benchmarks y https://stackmatix.com/blog/facebook-ads-cpm-by-country-2026 (2026). Blogs de proveedores; se contradicen.
- Hotmart, localización de contenido. https://hotmart.com/es/blog/localizacion-de-contenido (2025-2026). De parte interesada.
- Hotmart, plagio. https://hotmart.com/es/blog/evitar-plagio y política de uso responsable https://hotmart.com/es/legal/politicas-de-uso (2026). Oficial de la plataforma.
- DPL News, entrevista a Hotmart. https://dplnews.com/globalizacion-de-contenidos-por-medio-del-lenguaje-la-mayor-revolucion-de-la-ia-hotmart/ (2025). Cifra de "cuatro años" es de parte interesada.
- Hotmart, low ticket. https://hotmart.com/pt-br/blog/low-ticket . HeroSpark, precificación. https://herospark.com/guias/precificacao-de-infoprodutos . Stan, tripwire. https://stan.store/blog/tripwire-funnels/ (2025-2026). Blogs comerciales.
- Adyen, métodos de pago en Latam. https://www.adyen.com/pt_PT/guias-metodos-de-pagamento/america-latina ; PCMI. https://paymentscmi.com/insights/metodos-pagamento-mais-utilizados-america-latina-brasil-mexico-chile-peru-colombia-argentina/ ; Nuvei, México. https://www.nuvei.com/es/posts/how-consumers-in-mexico-prefer-to-pay-online-in-2026 (2025-2026). Procesadores de pago, razonablemente confiables.
- Translated.com, guía de español por mercados. https://translated.com/resources/english-to-spanish-translation-guide-20-markets ; arXiv 2505.09902 (2025). Proveedor de traducción; estudio académico.
- U.S. Copyright Office, Circular 14. https://www.copyright.gov/circs/circ14.pdf . Oficial, de EE.UU.; no aplica automáticamente a Uruguay ni Brasil.
- Indie Hackers y Starter Story (Gritty Spanish). https://www.starterstory.com/stories/gritty-spanish . Anecdóticos. El hilo de Indie Hackers sobre ventas en el mercado español no se pudo abrir (HTTP 403).
- Thinkific y ecommercefastlane sobre nichar plantillas. Consejos genéricos; la cifra del 85 % no tiene fuente.
